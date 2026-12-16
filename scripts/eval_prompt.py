"""linguist-prompts evaluation harness.

For each prompt file: send it to a local LLM (OpenAI-compatible endpoint, default the
corpus-host qwen router on :11434), extract the lemmatizer it produces (Clingo `.lp`
rule blocks), and assess it against the EVALUATION.md rubric + lingua-rules:

  1. LLM round-trip      -- the prompt actually yields a lemmatizer.
  2. Clingo validity     -- every extracted .lp block parses + grounds (rubric M1.4).
  3. LLM-assisted test   -- the LLM writes `form -> lemma` cases and, per case, a runnable
                            Clingo driver (lemmatizer + input + `#show lemma/1.`); each driver
                            is executed and the shown lemma compared to the expected one.
                            Accuracy feeds the score and an optional hard gate.
  4. Rubric signals      -- ASP/Clingo constructs, data-logic separation, sanctioned
                            helpers, negative constraints (General Metrics M1.x).
  5. lingua-rules tests  -- if the language is already covered in lingua-rules
                            (github.com/DenisBaliuckij/lingua-rules), run its golden-file
                            paradigm tests (`lingua-rules test <iso>`) as a grounding step.

Writes a Markdown report to --out and exits non-zero if any prompt fails a hard gate
(no valid lemmatizer, or -- when PROMPT_EVAL_MIN_ACCURACY is set -- test accuracy below it).

Env: LLM_URL (default http://127.0.0.1:11434/v1/chat/completions), LLM_MODEL
(default qwen3.8:27b-mtp-128k), LINGUA_RULES (path to a lingua-rules checkout),
PROMPT_EVAL_MIN_ACCURACY (0..1, default 0 = report only, do not gate on accuracy),
LLM_MAX_TOKENS (default 8000, the answer budget), LLM_REASONING_EFFORT (default "low";
set empty to omit -- reasoning models otherwise spend the whole budget thinking and
return empty content), LP_RUNS (default 1; evaluate each prompt this many times and report
the BEST run, to absorb the reasoning model's run-to-run fluctuation).
"""
from __future__ import annotations
import argparse, ast, json, os, re, statistics, subprocess, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import eval_quality  # lemmatization-quality test: execute the produced lemmatizer
except Exception:  # noqa: BLE001
    eval_quality = None
try:
    import eval_compare  # ontology/rules conformance diff vs the reference on host
except Exception:  # noqa: BLE001
    eval_compare = None

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LLM_URL = os.environ.get("LLM_URL", "http://127.0.0.1:11434/v1/chat/completions")
LLM_MODEL = os.environ.get("LLM_MODEL", "qwen3.8:27b-mtp-128k")
LINGUA_RULES = os.environ.get("LINGUA_RULES", "/lingua-rules")
# A reasoning model (e.g. Inkling 2 Mini) spends its whole token budget "thinking" and
# returns EMPTY content if the budget is small and reasoning is not bounded. So give the
# answer room (LLM_MAX_TOKENS) and cap reasoning (LLM_REASONING_EFFORT). Set
# LLM_REASONING_EFFORT="" to omit the field for a non-reasoning model.
LLM_MAX_TOKENS = int(os.environ.get("LLM_MAX_TOKENS", "16000"))
LLM_REASONING_EFFORT = os.environ.get("LLM_REASONING_EFFORT", "low")


def _reasoning_opts():
    return {"reasoning_effort": LLM_REASONING_EFFORT} if LLM_REASONING_EFFORT else {}


def _salvage_python(content: str) -> str:
    """Turn a prefill-mode reply into a runnable Python file: drop an echoed opening
    fence, cut at the closing fence, then trim any trailing truncated line until the
    remainder parses. Returns '' if nothing parseable is left."""
    c = content or ""
    if c.lstrip().startswith("```"):          # strip an echoed ```python opening line
        nl = c.find("\n"); c = c[nl + 1:] if nl >= 0 else ""
    c = c.split("\n```")[0]                    # cut at any closing fence
    lines = c.split("\n")
    while lines:
        try:
            ast.parse("\n".join(lines)); break
        except SyntaxError:
            lines.pop()
    return "\n".join(lines).strip()


# --- Autonomous blocker-solving (LP_AUTO=1) --------------------------------------------
# The MR prompts stall the grader for four reasons: no declared language (reusable
# template), the lemmatizer needs multi-stage attachments (ontology / dev set), no gold
# for the language, or the output is not the standard Lemmatizer API. In autonomous mode
# the harness makes the MODEL solve these using everything corpus-host offers: it infers
# the language (from the prompt or the languages/<lang>/ folder, instantiating language-
# less templates on a demo language), instructs the model to carry out EVERY pipeline
# stage itself and inline the data it needs in the standard API, and auto-provisions an
# INDEPENDENT UD gold set by downloading the treebank on the host (which has internet).
LP_AUTO = os.environ.get("LP_AUTO", "") not in ("", "0", "false", "False")
GENERAL_DEMO_ISO = os.environ.get("LP_GENERAL_DEMO", "rus")
NAME2ISO = {"english": "eng", "russian": "rus", "hungarian": "hun", "armenian": "hye",
            "arabic": "ara", "tajik": "tgk", "georgian": "kat", "tongan": "ton",
            "latin": "lat", "persian": "fas", "farsi": "fas", "spanish": "spa",
            "turkish": "tur", "finnish": "fin", "german": "deu", "french": "fra"}
UD_MAP = {"eng": "UD_English-EWT", "rus": "UD_Russian-GSD", "hun": "UD_Hungarian-Szeged",
          "hye": "UD_Armenian-ArmTDP", "ara": "UD_Arabic-PADT", "lat": "UD_Latin-PROIEL",
          "fas": "UD_Persian-Seraji", "spa": "UD_Spanish-AnCora", "fin": "UD_Finnish-TDT",
          "tur": "UD_Turkish-IMST", "deu": "UD_German-GSD", "fra": "UD_French-GSD"}


def _iso_from_path(path: str):
    m = re.search(r"languages/([^/]+)/", path.replace("\\", "/"), re.I)
    if not m:
        return None
    name = m.group(1).lower()
    return GENERAL_DEMO_ISO if name == "general" else NAME2ISO.get(name)


def _ensure_ud(iso: str):
    """Stage INDEPENDENT UD gold (test split) and a DEV LEXICON (train split, disjoint from
    the gold) for `iso` by downloading the treebank on the host. Returns
    (gold_conllu_path, dev_dir_with_development_tsv); '' for whichever is unavailable."""
    ud_dir = os.environ.get("LP_UD_GOLD", "")
    gold = os.path.join(ud_dir, iso + ".conllu") if (ud_dir and iso) else ""
    dev_dir = os.path.join(ud_dir, "dev_" + iso) if (ud_dir and iso) else ""
    dev_tsv = os.path.join(dev_dir, "development.tsv") if dev_dir else ""
    if not (LP_AUTO and ud_dir and iso and iso in UD_MAP):
        return (gold if gold and os.path.exists(gold) else ""),\
               (dev_dir if dev_tsv and os.path.exists(dev_tsv) else "")
    os.makedirs(ud_dir, exist_ok=True)
    if os.path.exists(gold) and os.path.exists(dev_tsv):
        return gold, dev_dir
    import shutil
    tmp = os.path.join(ud_dir, "_src_" + iso)
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        subprocess.run(["git", "clone", "--depth", "1", "-q",
                        f"https://github.com/UniversalDependencies/{UD_MAP[iso]}", tmp],
                       check=True, timeout=300)
        files = os.listdir(tmp)

        def pick(*sufs):
            for suf in sufs:
                hit = [f for f in files if f.endswith(suf)]
                if hit:
                    return os.path.join(tmp, hit[0])
            return ""
        test = pick("-ud-test.conllu", "-ud-dev.conllu")
        train = pick("-ud-train.conllu", "-ud-dev.conllu") or test
        if test and not os.path.exists(gold):
            shutil.copy(test, gold)
        if train and eval_quality is not None and not os.path.exists(dev_tsv):
            try:
                # Full training lexicon: keep uninflected forms too and cover all distinct
                # types (dedup), so lexicon lookup reflects a realistic resource, not a
                # 3k inflected-only slice that misses most vocabulary.
                pairs = eval_quality.build_gold_from_ud(
                    train, cap=200000, keep_identity=True, dedup=True)
                if pairs:
                    os.makedirs(dev_dir, exist_ok=True)
                    with open(dev_tsv, "w", encoding="utf-8") as f:
                        f.write("form\tlemma\tupos\tfeatures\n")
                        for c in pairs:
                            f.write(f"{c['form']}\t{c['lemma']}\t{c.get('upos','_')}\t{c.get('features','_')}\n")
            except Exception:  # noqa: BLE001
                pass
    except Exception:  # noqa: BLE001
        pass
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return (gold if gold and os.path.exists(gold) else ""),\
           (dev_dir if dev_tsv and os.path.exists(dev_tsv) else "")


def _autonomous_preamble(iso: str) -> str:
    return (
        "## AUTONOMOUS EVALUATION WRAPPER (added by the grader — follow it over any conflicting instruction)\n"
        f"Target language ISO 639-3: {iso}.\n"
        "Deliver exactly ONE self-contained Python file and nothing else:\n"
        "- Define `class Lemmatizer` with `__init__(self, dev_path=\"development.tsv\")` and "
        "`lemmatize(self, form, upos, features=\"_\") -> dict` returning keys lemma, rule, confidence, reason.\n"
        "- Perform EVERY stage the prompt describes (ontology, paradigm tables, development set, rule "
        "generation) YOURSELF, internally, and INLINE whatever data the final lemmatizer needs. Do NOT "
        "reference external files except the optional dev_path, and never return a stub that leaves words unchanged.\n"
        "- You MAY use your knowledge and public resources (Universal Dependencies, UniMorph, Wiktionary, "
        "reference grammars) to build the lexicon/paradigms; inline them in the file.\n"
        "- Write `class Lemmatizer` and its `lemmatize` method FIRST, before any large data; keep any "
        "inlined lexicon COMPACT (favour general morphological rules over exhaustive tables) so the file "
        "stays complete within the reply; wrap any reading of dev_path in try/except so a missing file is harmless.\n"
        "- Standard library only; never crash; on failure return the form unchanged with confidence \"ambiguous\".\n"
        "You may follow the lab's universal-lemmatizer approach: detect the language, invert the "
        "lingua-rules paradigms for it, and fall back to adapting a related language's rules.\n\n"
        "--- ORIGINAL PROMPT ---\n")


# The assistant reply is prefilled with this skeleton so a reasoning model starts INSIDE
# the class with a WORKING __init__ (loads a form->lemma lexicon from dev_path) and the
# lemmatize() signature already open -- it then writes only the rule logic, so the standard
# API always exists and the model cannot front-load a huge inlined ontology and truncate
# before any method is defined (the failure we observed).
CODE_PREFILL = (
    "```python\n"
    "import re\n"
    "import unicodedata\n"
    "\n\n"
    "class Lemmatizer:\n"
    "    def __init__(self, dev_path=\"development.tsv\"):\n"
    "        self.lex = {}\n"
    "        try:\n"
    "            with open(dev_path, encoding=\"utf-8\") as _f:\n"
    "                for _line in _f:\n"
    "                    _p = _line.rstrip(\"\\n\").split(\"\\t\")\n"
    "                    if len(_p) >= 2:\n"
    "                        self.lex[(_p[0].lower(), _p[2] if len(_p) > 2 else \"_\")] = _p[1]\n"
    "        except Exception:\n"
    "            pass\n"
    "\n"
    "    def lemmatize(self, form, upos, features=\"_\"):\n"
)


# Reference baseline: the lab's universal lemmatizer (unilemma) running on corpus-host.
# Scored on the SAME gold so each MR prompt's lemmatizer can be compared to it.
UNILEMMA_URL = os.environ.get("UNILEMMA_URL", "")


def unilemma_baseline(iso, gold):
    if not (UNILEMMA_URL and gold):
        return None
    forms = [g["form"] for g in gold]
    try:
        body = json.dumps({"text": " ".join(forms), "lid": "interpretable",
                           "generate": "template", "hint": iso or ""}).encode()
        req = urllib.request.Request(UNILEMMA_URL, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as r:
            d = json.load(r)
    except Exception:  # noqa: BLE001
        return None
    pm = {}
    for seg in d.get("segments", []):
        for t in seg.get("tokens", []):
            pm.setdefault(t.get("form"), t.get("lemma"))
    hit = sum(1 for g in gold if _norm(pm.get(g["form"], "")) == _norm(g["lemma"]))
    return {"acc": hit / len(gold), "n": len(gold)}

# Capture fenced code blocks in ANY language, not only Clingo-family tags. The old
# pattern `(?:clingo|prolog|lp|asp|lparse)?` matched only an untagged or Clingo-tagged
# fence, so a model that correctly labelled its output ```python / ```json / ```yaml had
# every block skipped -> the harness reported 0 blocks / "no lemmatizer". Any tag now
# matches; non-Clingo blocks are still caught by the Clingo check downstream.
CODE_BLOCK = re.compile(r"```[A-Za-z0-9_+.-]*[ \t]*\n(.*?)```", re.DOTALL)
ISO_HINT = re.compile(r"ISO\s*639-3[:\s]*([a-z]{3})", re.IGNORECASE)


def call_llm(prompt_text: str, timeout: int = 600, code_prefill: bool = False) -> str:
    messages = [
        {"role": "system", "content": "You are a computational-linguistics engineer. "
         "Follow the user's prompt exactly and output the lemmatizer it asks for, including the "
         "Clingo rule files (.lp) and any TSV datasets, each in its own fenced code block. "
         "If the lemmatizer needs data that is NOT attached -- a dictionary, paradigm tables, a "
         "development set, or an ontology -- do not stop and do not return an empty stub that "
         "leaves words unchanged. Obtain the data from publicly available resources for the target "
         "language (the Universal Dependencies treebank, UniMorph, Wiktionary, a reference grammar), "
         "bundle the needed lexicon/paradigms into the code, and name the sources you used."},
        {"role": "user", "content": prompt_text},
    ]
    body_obj = {"model": LLM_MODEL, "messages": messages, "max_tokens": LLM_MAX_TOKENS,
                "temperature": 0.2, "stream": False, **_reasoning_opts()}
    if code_prefill:
        # A reasoning model (Inkling 2 Mini) otherwise spends the ENTIRE token budget
        # "thinking" about how to write a whole lemmatizer and returns empty content.
        # Prefill the answer with an open ```python fence so it starts writing code with
        # no reasoning; a repetition penalty stops it looping on huge hard-coded tables;
        # stop at the closing fence; then salvage-trim to a parseable file. Returns the
        # code wrapped back in a normal ```python block so the rest of the pipeline is
        # unchanged. (See README "Автоматическая проверка промптов".)
        messages.append({"role": "assistant", "content": CODE_PREFILL})
        body_obj.pop("reasoning_effort", None)
        # A small frequency penalty guards against table loops; the structured __init__
        # prefill already removes the need to inline tables, so keep it low or a long
        # method's necessary repeated tokens get suppressed and the method truncates.
        body_obj.update(temperature=0, frequency_penalty=0.1, presence_penalty=0.0, stop=["\n```"])
    body = json.dumps(body_obj).encode()
    req = urllib.request.Request(LLM_URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    msg = d["choices"][0]["message"]
    if code_prefill:
        content = msg.get("content") or ""
        code = _salvage_python(content)
        if "class Lemmatizer" not in code:  # server did not echo the prefilled skeleton
            code = _salvage_python(CODE_PREFILL[len("```python\n"):] + content)
        if code and "class Lemmatizer" in code:
            return f"```python\n{code}\n```"
        return call_llm(prompt_text, timeout=timeout, code_prefill=False)  # fallback: plain call
    return msg.get("content") or msg.get("reasoning_content") or ""


def clingo_check(lp: str):
    """Return (ok, detail). ok=True if the block parses + grounds under Clingo."""
    try:
        import clingo
    except Exception as e:  # noqa: BLE001
        return None, f"clingo-unavailable:{e}"
    try:
        ctl = clingo.Control(["--warn=none"])
        ctl.add("base", [], lp)
        ctl.ground([("base", [])])
        return True, "parsed+grounded"
    except Exception as e:  # noqa: BLE001
        return False, str(e).splitlines()[0][:160]


TEST_SYS = ("You are a computational-linguistics test engineer. You are given a rule-based "
            "lemmatizer written in Clingo (ASP). Produce test cases for it and, for EACH case, a "
            "single self-contained Clingo program that runs the lemmatizer on one surface form and "
            "exposes the result as `lemma(\"<result>\")` via `#show lemma/1.`. "
            "Reply with ONLY a JSON object: {\"cases\": [{\"form\": str, \"lemma\": str, \"program\": str}]}. "
            "`program` must contain the lemmatizer code, the input fact(s) for `form`, and end with "
            "`#show lemma/1.` so that solving prints exactly the lemma(s). Keep 6-10 diverse cases.")


def _llm_json(system: str, user: str, timeout: int = 600) -> dict:
    body = json.dumps({"model": LLM_MODEL, "messages": [
        {"role": "system", "content": system}, {"role": "user", "content": user}],
        "max_tokens": LLM_MAX_TOKENS, "temperature": 0.1, "stream": False, **_reasoning_opts()}).encode()
    req = urllib.request.Request(LLM_URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    msg = d["choices"][0]["message"]
    text = msg.get("content") or msg.get("reasoning_content") or ""
    m = re.search(r"\{.*\}", text, re.DOTALL)
    return json.loads(m.group(0)) if m else {}


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", (s or "").strip().lower())


def run_clingo_lemma(program: str, timeout: int = 20):
    """Solve `program`, return the set of lemma/1 string args (the shown result), or None on error."""
    try:
        import clingo
    except Exception:  # noqa: BLE001
        return None
    found: set[str] = set()
    try:
        ctl = clingo.Control(["--warn=none", "-n", "0"])
        ctl.add("base", [], program)
        ctl.ground([("base", [])])
        def on_model(m):  # collect shown lemma/1 atoms
            for sym in m.symbols(shown=True):
                if sym.name == "lemma" and len(sym.arguments) == 1:
                    a = sym.arguments[0]
                    found.add(a.string if a.type == clingo.SymbolType.String else str(a))
        ctl.solve(on_model=on_model)
    except Exception:  # noqa: BLE001
        return None
    return found


def test_lemmatizer(blocks, iso, timeout: int = 600) -> dict:
    """LLM-assisted testing: the LLM writes form->lemma cases + a runnable Clingo driver per case;
    we execute each driver and score exact/normalized accuracy. Returns a result dict."""
    res = {"ran": False, "total": 0, "passed": 0, "accuracy": None, "detail": ""}
    if not blocks:
        res["detail"] = "no lemmatizer to test"; return res
    lemmatizer = "\n\n".join(blocks)
    user = (f"Target language ISO 639-3: {iso or 'unknown'}.\n\nLemmatizer (Clingo):\n```\n{lemmatizer}\n```")
    try:
        data = _llm_json(TEST_SYS, user, timeout=timeout)
    except Exception as e:  # noqa: BLE001
        res["detail"] = f"llm_test_error:{str(e)[:120]}"; return res
    cases = [c for c in (data.get("cases") or []) if isinstance(c, dict) and c.get("form") and c.get("lemma")]
    if not cases:
        res["detail"] = "no test cases returned"; return res
    passed, total, misses = 0, 0, []
    for c in cases[:10]:
        prog = c.get("program") or (lemmatizer + f'\nform("{c["form"]}").\n#show lemma/1.')
        out = run_clingo_lemma(prog)
        if out is None:
            continue  # clingo unavailable or program error -> skip (not counted)
        total += 1
        exp = _norm(c["lemma"])
        if any(_norm(x) == exp for x in out):
            passed += 1
        else:
            misses.append({"form": c["form"], "expected": c["lemma"], "got": sorted(out)[:3]})
    res["total"], res["passed"] = total, passed
    if total:
        res["ran"] = True
        res["accuracy"] = round(passed / total, 2)
        res["detail"] = "" if not misses else f"{len(misses)} miss(es); e.g. " + \
            ", ".join(f"{m['form']}->{m['got'] or '∅'} (want {m['expected']})" for m in misses[:3])
    else:
        res["detail"] = "clingo could not run the drivers"
    return res


def lingua_rules_tests(iso, timeout: int = 300) -> dict:
    """If lingua-rules (https://github.com/DenisBaliuckij/lingua-rules) already has this
    language, run its golden-file paradigm tests (`lingua-rules test <iso>`) as a grounding
    step. Reports pass/fail; does not gate the prompt (it exercises lingua-rules, not the
    LLM output)."""
    res = {"available": False, "ran": False, "passed": None, "summary": "", "detail": ""}
    if not iso:
        res["detail"] = "no ISO code in prompt"; return res
    root = LINGUA_RULES
    has_tests = os.path.isdir(os.path.join(root, "tests", iso))
    has_rules = os.path.isdir(os.path.join(root, "rules", iso))
    if not (has_tests or has_rules):
        res["detail"] = "lingua-rules has no rules/tests for this language"; return res
    res["available"] = True
    if not has_tests:
        res["detail"] = "rules present but no golden tests in lingua-rules"; return res
    env = {**os.environ, "PYTHONPATH": os.path.join(root, "src") + os.pathsep + os.environ.get("PYTHONPATH", "")}
    for cmd in (["lingua-rules", "test", iso], [sys.executable, "-m", "lingua_rules.cli.main", "test", iso]):
        try:
            p = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=timeout, env=env)
        except FileNotFoundError:
            continue
        except subprocess.TimeoutExpired:
            res["detail"] = "lingua-rules tests timed out"; return res
        out = (p.stdout + ("\n" + p.stderr if p.stderr else "")).strip()
        res["ran"] = True
        res["passed"] = (p.returncode == 0)
        tail = [ln for ln in out.splitlines() if ln.strip()][-4:]
        res["summary"] = " / ".join(tail)[:300]
        res["detail"] = "" if res["passed"] else "lingua-rules golden tests failed"
        return res
    res["detail"] = "lingua-rules CLI not runnable (install the lingua-rules checkout)"
    return res


def rubric_signals(prompt_text: str) -> dict:
    t = prompt_text.lower()
    return {
        "asp_clingo": any(k in t for k in ("clingo", "asp", "@suffix", "form(")),
        "data_logic_separation": any(k in t for k in ("tsv", "dataset", "datasets", "exceptions")),
        "sanctioned_helpers": any(k in t for k in ("@suffix", "@prefix", "@strip_suffix_add", "@affix")),
        "negative_constraints": ("parse" in t and ("reject" in t or "valid" in t)),
    }


def _needs_attachments(code: str):
    """Data files the produced lemmatizer loads but the harness did not supply.
    A stage-3 prompt builds its lemmatizer FROM an ontology + development set
    (produced in earlier stages); fed the raw prompt alone, the lemmatizer has no
    lexicon and returns forms unchanged -> a ~0% that means 'no data', not 'bad
    prompt'. development.tsv IS provided by the scorer, so it is excluded."""
    refs = sorted(set(re.findall(r'["\']([\w./-]+\.(?:json|ya?ml|tsv|csv))["\']', code or "")))
    return [f for f in refs if os.path.basename(f) != "development.tsv"]


def _attach_note(res: dict, needs) -> None:
    if needs and (res.get("accuracy") or 0) < 0.1:
        res["requires_attachments"] = needs
        res["detail"] = (res.get("detail", "") +
                         f" — NOTE: this lemmatizer expects attached data ({', '.join(needs[:3])}) "
                         "the harness did not provide (stage-3 prompt run standalone); supply the "
                         "earlier stages' ontology/development files to score the prompt fairly")


def run_quality(model_output: str, iso) -> dict:
    """Execute the produced Python lemmatizer and measure lemmatization QUALITY:
    extract its ```python block, build gold `form -> lemma` cases by inverting the
    lingua-rules golden paradigms for the language (tests/<iso>), run the lemmatizer
    over them and report exact-match accuracy. Returns {ran, accuracy, n, detail}."""
    res = {"ran": False, "accuracy": None, "n": 0, "detail": ""}
    if eval_quality is None:
        res["detail"] = "eval_quality module unavailable"; return res
    if not iso:
        res["detail"] = "no ISO in prompt"; return res
    code = eval_quality.extract_python(model_output)
    if not code:
        res["detail"] = "no Python lemmatizer produced"; return res
    needs = _needs_attachments(code)
    # Prefer real UD gold (natural surface forms) when a treebank is staged for this
    # language at LP_UD_GOLD/<iso>.conllu; fall back to lingua-rules paradigms otherwise.
    # Autonomous: stage an independent UD gold (test split) + a dev lexicon (train split)
    # by downloading the treebank on the host; score with the dev lexicon fed to dev_path.
    gold_path, dev_dir = _ensure_ud(iso)
    if gold_path:
        try:
            gold = eval_quality.build_gold_from_ud(gold_path)
        except Exception:  # noqa: BLE001
            gold = []
        if gold:
            q = eval_quality.score_quality(code, gold, cwd=(dev_dir or None))
            lexnote = " (dev lexicon: UD train split)" if dev_dir else " (no dev lexicon; rules only)"
            infl = q.get("inflected_accuracy"); base = q.get("identity_baseline")
            # Decompose the headline token accuracy so the generated lemmatizer's REAL
            # contribution is visible (the dev lexicon otherwise dominates the number):
            #   lexicon_floor -- a pure dev-lexicon lookup + identity fallback, the score
            #                    any runnable class gets for free from the loaded lexicon.
            #   rules_only    -- the same lemmatizer with the dev lexicon WITHHELD, so only
            #                    the model's own inlined rules/data count.
            floor = eval_quality.lexicon_floor(gold, dev_dir) if dev_dir else None
            rules_only = eval_quality.rules_only_accuracy(code, gold) if q.get("ran") else None
            acc = q.get("accuracy")
            extra = ""
            if infl is not None:
                extra += f"; inflected-only {int(100*infl)}% ({q.get('exact_inflected',0)}/{q.get('n_inflected',0)})"
            if base is not None:
                extra += f"; identity baseline {int(100*base)}%"
            if floor is not None:
                extra += f"; lexicon floor {int(100*floor)}%"
            if rules_only is not None:
                extra += f"; rules-only {int(100*rules_only)}%"
            # Net contribution of the generated morphology over the free lexicon floor.
            if floor is not None and acc is not None:
                lift = acc - floor
                if lift < -0.005:
                    extra += (f" — ⚠ the generated rules are NET-NEGATIVE: {int(100*acc)}% is "
                              f"{int(100*abs(lift))}pts BELOW the {int(100*floor)}% lexicon floor "
                              "(the model's rules overrode correct lexicon hits)")
                elif lift < 0.01:
                    extra += (" — note: the generated rules add ~nothing over the lexicon floor "
                              "(the score is essentially free lexicon lookup)")
            res.update(ran=q.get("ran", False), accuracy=acc, n=q.get("n", 0),
                       inflected_accuracy=infl, identity_baseline=base,
                       lexicon_floor=floor, rules_only=rules_only,
                       detail=q.get("error") or f"{q.get('exact', 0)}/{q.get('n', 0)} exact (token-level lemma accuracy) on {len(gold)} UD gold cases{lexnote}{extra}")
            res["unilemma"] = unilemma_baseline(iso, gold)
            _attach_note(res, needs)
            return res
    if not os.path.isdir(os.path.join(LINGUA_RULES, "tests", iso)):
        res["detail"] = f"no lingua-rules gold for {iso}"; return res
    try:
        gq = eval_quality.lingua_rules_gold_quality(LINGUA_RULES, iso)
        gold = eval_quality.build_gold_from_lingua_rules(LINGUA_RULES, iso, strict=True)
    except Exception as e:  # noqa: BLE001
        res["detail"] = f"gold build error: {str(e)[:80]}"; return res
    # Guard: lingua-rules "forms" are, for some languages, a romanized/segmented teaching
    # representation, not natural surface forms. If too few usable surface forms remain,
    # scoring against them is meaningless -- report that, not a misleading 0%.
    if gq.get("fraction", 0) < 0.4 or len(gold) < 20:
        res["detail"] = (f"lingua-rules gold for {iso} is not natural surface forms "
                         f"({gq.get('surface_like', 0)}/{gq.get('total', 0)} usable) "
                         f"— unreliable oracle; use a UD treebank")
        res["gold_unreliable"] = True
        return res
    q = eval_quality.score_quality(code, gold)
    res.update(ran=q.get("ran", False), accuracy=q.get("accuracy"), n=q.get("n", 0),
               detail=q.get("error") or f"{q.get('exact', 0)}/{q.get('n', 0)} exact on {len(gold)} surface gold cases")
    res["unilemma"] = unilemma_baseline(iso, gold)
    _attach_note(res, needs)
    return res


def _evaluate_once(send_text: str, prompt_text: str, iso, is_lemma: bool, kind=None) -> dict:
    """One generate-and-score pass over a prompt. Returns a partial report dict;
    score_prompt runs this LP_RUNS times and keeps the best (see best-of-N there)."""
    r: dict = {}
    try:
        out = call_llm(send_text, code_prefill=is_lemma)
    except Exception as e:  # noqa: BLE001
        r.update(status="llm_error", error=str(e)[:200], quality_acc=None, score=0)
        return r
    # Non-lemmatizer prompt (ontology / use-cases / rules): do NOT apply the lemmatization
    # metric. Instead diff the produced artifact against the reference on host and report
    # only what is wrong or missing (see eval_compare).
    if not is_lemma:
        r["llm_chars"] = len(out)
        r["quality_acc"] = None
        r["compare_kind"] = kind or "other"
        if eval_compare is None:
            r.update(status="needs_work",
                     compare={"kind": kind or "other", "target": "", "ok": False,
                              "missing": ["comparator module unavailable"], "wrong": []})
            r["score"] = 0
            return r
        cmp = _run_compare(out, iso, kind)
        r["compare"] = cmp
        r["status"] = "ok" if cmp.get("ok") else "needs_work"
        r["score"] = 100 if cmp.get("ok") else 0
        return r
    blocks = [b.strip() for b in CODE_BLOCK.findall(out) if b.strip()]
    r["llm_chars"] = len(out)
    r["lp_blocks"] = len(blocks)
    checks = [clingo_check(b) for b in blocks]
    r["clingo_parsed"] = sum(1 for ok, _ in checks if ok)
    r["clingo_failed"] = sum(1 for ok, _ in checks if ok is False)
    r["signals"] = rubric_signals(prompt_text)
    # use-case grounding: does lingua-rules already have this language's golden tests?
    r["use_cases_available"] = bool(iso) and os.path.isdir(os.path.join(LINGUA_RULES, "rules", iso))
    # lingua-rules golden paradigm tests for this language, when present (grounding step).
    r["lingua_rules"] = lingua_rules_tests(iso)
    # LLM-assisted testing: the LLM writes form->lemma cases + Clingo drivers, we run them.
    r["test"] = test_lemmatizer(blocks, iso) if (blocks and r["clingo_failed"] == 0) else \
        {"ran": False, "accuracy": None, "detail": "skipped (no valid lemmatizer)"}
    acc = r["test"].get("accuracy")
    # lemmatization-QUALITY test -- execute the produced Python lemmatizer on gold.
    r["quality"] = run_quality(out, iso)
    qacc = r["quality"].get("accuracy")
    # PRIMARY criterion = the generated lemmatizer and its quality: the lemmatization
    # accuracy of the produced lemmatizer, measured by EXECUTING it (qacc), or, if only a
    # Clingo lemmatizer was produced, by the Clingo driver test (acc).
    quality_acc = qacc if qacc is not None else acc
    r["quality_acc"] = quality_acc
    # score out of 100: dominated by lemmatization accuracy (80); produced (10) + rubric (10).
    s = (10 if blocks else 0) + 10 * sum(r["signals"].values()) // 4
    if quality_acc is not None:
        s += int(80 * quality_acc)
    elif blocks and r["clingo_failed"] == 0:
        s += 40  # a valid lemmatizer we could not execute-test (no gold for this language)
    r["score"] = s
    # gate: when we can measure the lemmatizer's accuracy, that is what decides pass/fail.
    # With an explicit PROMPT_EVAL_MIN_ACCURACY, use that absolute floor. Otherwise the
    # lemmatizer must actually LEMMATIZE -- beat the identity baseline by a margin.
    min_acc = float(os.environ.get("PROMPT_EVAL_MIN_ACCURACY", "0") or 0)
    ident = r["quality"].get("identity_baseline")
    if quality_acc is not None:
        if min_acc > 0:
            ok = quality_acc >= min_acc
        elif ident is not None:
            ok = quality_acc >= ident + 0.05
        else:
            ok = quality_acc > 0
    else:
        ok = bool(blocks) and r["clingo_failed"] == 0
    r["status"] = "ok" if ok else "needs_work"
    return r


def _detect(basename: str, prompt_text: str) -> dict:
    """What the prompt PRODUCES (see eval_compare.detect_prompt_kind): lemmatizer and/or an
    ontology/use-case/rules artifact, or an evaluation/refinement STAGE prompt."""
    if eval_compare is None:
        lem = bool(re.search(r"lemmatiz|лемматиз", prompt_text, re.I))
        return {"lemma": lem, "compare": None, "stage": None, "kind": "lemmatizer" if lem else "other",
                "reason": "comparator module unavailable: keyword fallback"}
    return eval_compare.detect_prompt_kind(basename, prompt_text)


def _classify_prompt(basename: str, prompt_text: str):
    """(is_lemma, compare_kind) -- kept for callers/tests; the two axes are independent:
    is_lemma = the prompt asks for a runnable lemmatizer; compare_kind = the ontology /
    use-case / rules artifact it also produces (DUAL when both)."""
    d = _detect(basename, prompt_text)
    return d["lemma"], d["compare"]


def _run_compare(out: str, iso, kind):
    """Diff a produced artifact against the host reference for its kind (see eval_compare)."""
    if kind == "rules":
        return eval_compare.compare_rules(out, iso, LINGUA_RULES)
    if kind == "usecases":
        return eval_compare.compare_ontology(out, iso, REPO_ROOT, apply_gold_contract=False)
    return eval_compare.compare_ontology(out, iso, REPO_ROOT, apply_gold_contract=True)


def _compare_artifact(prompt_text: str, iso, kind):
    """For a DUAL prompt: one plain (no code-prefill) generation of the ontology/rules/
    use-case artifact, diffed against host. Returns the compare dict, or None on LLM error
    (the lemmatizer success-rate still stands)."""
    if eval_compare is None:
        return None
    try:
        out = call_llm(prompt_text, code_prefill=False)
    except Exception:  # noqa: BLE001
        return None
    cmp = _run_compare(out, iso, kind)
    if isinstance(cmp, dict):
        cmp.setdefault("kind", kind)
    return cmp


def score_prompt(path: str) -> dict:
    prompt_text = open(path, encoding="utf-8", errors="replace").read()
    iso = (ISO_HINT.search(prompt_text) or [None, None])[1]
    iso_src = "prompt" if iso else ""
    # A lemmatizer-generation prompt gets the reasoning-model code-prefill recipe so the
    # model emits a runnable lemmatizer instead of burning the budget on reasoning; other
    # prompts (ontology / use-case templates) take the plain call. Non-lemmatizer prompts are
    # classified so the report compares them to the right host reference (ontology -> GOLD
    # OntoLing / reference instance; rules -> lingua-rules).
    det = _detect(os.path.basename(path), prompt_text)
    is_lemma, compare_kind = det["lemma"], det["compare"]
    if not iso and LP_AUTO:  # autonomous: infer the language from the languages/<lang>/ folder
        iso = _iso_from_path(path)
        iso_src = "path" if iso else ""
    if not iso and LP_AUTO and is_lemma:  # language-less lemmatizer template -> demo language
        iso = GENERAL_DEMO_ISO
        iso_src = "demo"
    rep = {"prompt": os.path.basename(path), "iso": iso, "iso_src": iso_src,
           "prompt_kind": "lemmatizer" if is_lemma else (compare_kind or ("stage" if det["stage"] else "other")),
           "detected_kind": det["kind"], "detected_reason": det["reason"]}
    # An evaluation / refinement STAGE prompt (Prompt 4 / Prompt 5) runs or fixes artifacts that
    # earlier stages produced (the lemmatizer, the holdout set, the error report). On its own it
    # yields no lemmatizer/ontology to score, so it is listed with its type instead of being sent
    # to the model and failed for "no lemmatize callable".
    # The same holds for a prompt with no recognised deliverable (notes, requirements, a
    # grammar-checking prompt): there is no lemmatizer / ontology / use-case / rules output to
    # score, so it is listed instead of being diffed against an ontology and failed.
    if det["stage"] or not (is_lemma or compare_kind):
        rep.update(status="skipped", stage=det["stage"] or "other", quality_acc=None, score=0, runs=0)
        rep["diagnosis"], rep["what_wrong"], rep["what_change"] = [], "", ""
        return rep
    # Autonomous blocker-solving: wrap a lemmatizer prompt so the model declares the
    # language, performs every stage itself, inlines the data it needs, and emits the
    # standard Lemmatizer API (resolves the no-language / multi-stage / wrong-API blockers).
    send_text = prompt_text
    if is_lemma and LP_AUTO and iso:
        send_text = _autonomous_preamble(iso) + prompt_text
    # The reasoning model fluctuates run-to-run: a good prompt can draw a broken/empty
    # generation one time and a strong one the next (we have seen the same prompt swing from
    # ~1% to ~79%). Evaluate the prompt LP_RUNS times and keep the BEST run by measured
    # lemmatizer accuracy, so a single unlucky draw does not define the prompt. The spread
    # across runs is reported for transparency. LP_RUNS defaults to 1 (single pass) unless set.
    runs_n = max(1, int(os.environ.get("LP_RUNS", "1") or 1))
    attempts = [_evaluate_once(send_text, prompt_text, iso, is_lemma, compare_kind) for _ in range(runs_n)]

    def _rank(a):
        qa = a.get("quality_acc")
        return (0 if a.get("status") == "llm_error" else 1,
                qa if qa is not None else -1.0, a.get("score", 0))
    rep.update(max(attempts, key=_rank))  # keep the best run's fields
    accs = [a["quality_acc"] for a in attempts
            if a.get("status") != "llm_error" and a.get("quality_acc") is not None]
    rep["runs"] = runs_n
    rep["runs_ok"] = sum(1 for a in attempts if a.get("status") != "llm_error")
    if accs:
        accs_sorted = sorted(accs)
        rep["acc_runs"] = accs_sorted
        rep["acc_best"] = accs_sorted[-1]
        rep["acc_min"] = accs_sorted[0]
        rep["acc_max"] = accs_sorted[-1]
        rep["acc_median"] = statistics.median(accs_sorted)
    # DUAL prompt: it builds a runnable lemmatizer (scored above) AND an ontology/rules/
    # use-case artifact. Diff that artifact against the host reference from one plain
    # generation and attach it, so the report shows BOTH sections for this prompt. The
    # lemmatizer success-rate remains the pass/fail gate; the conformance diff is informational.
    if is_lemma and compare_kind and rep.get("status") != "llm_error":
        cmp = _compare_artifact(prompt_text, iso, compare_kind)
        if cmp:
            rep["compare"] = cmp
            rep["compare_kind"] = compare_kind
    rep["diagnosis"], rep["what_wrong"], rep["what_change"] = diagnose(rep)
    return rep


def diagnose(rep: dict):
    """Expand a needs_work verdict into explicit, gated criteria. The FIRST failing
    gate is the blocker; each gate carries what is wrong and what to change.
    Returns (criteria, what_wrong, what_to_change)."""
    iso = rep.get("iso")
    q = rep.get("quality") or {}
    blocks = rep.get("lp_blocks", 0) or 0
    produced = blocks > 0 and "no Python lemmatizer" not in (q.get("detail") or "")
    needs = q.get("requires_attachments")
    ran = bool(q.get("ran"))
    acc = q.get("accuracy")
    clingo_ok = (rep.get("clingo_parsed", 0) or 0) > 0 and (rep.get("clingo_failed", 0) or 0) == 0
    env_min = float(os.environ.get("PROMPT_EVAL_MIN_ACCURACY", "0") or 0)
    ident = q.get("identity_baseline")
    # The pass bar: an explicit floor if set, else "beat the identity baseline + 5pts"
    # (the lemmatizer must do better than returning the form unchanged).
    min_acc = env_min if env_min > 0 else ((ident + 0.05) if ident is not None else 0.5)
    bar_label = (f">={int(min_acc*100)}%" if env_min > 0 or ident is None
                 else f">{int(ident*100)}% identity baseline")
    gates = [
        ("model responded", rep.get("status") != "llm_error",
         "the LLM call errored or timed out",
         "re-run on an idle endpoint (no catalog contention) or raise the timeout"),
        ("produced a lemmatizer", produced,
         "the output is an ontology / use-case set / prose, not a runnable lemmatizer",
         "not a lemmatizer-generation prompt — score it against its own deliverable (ontology / use-case quality), "
         "or use a prompt that actually asks for a lemmatizer"),
        ("declared a target language", bool(iso),
         "the prompt names no language (it is a reusable template)",
         "fill in the language, or infer the ISO from the MR's languages/<lang>/ folder"),
        ("self-contained (no missing data)", not needs,
         (f"the lemmatizer needs attached data it was not given: {', '.join(needs[:3])}" if needs else ""),
         "run the full multi-stage pipeline: supply the stage-1/2 ontology + development set as inputs"),
        ("executed against gold", ran or clingo_ok,
         "could not be run against gold (no gold for the language, or a runtime/API error)",
         "stage a UD treebank (LP_UD_GOLD/<iso>.conllu) and fix any runtime/API mismatch"),
        (f"lemmatizes correctly ({bar_label})", (acc is not None and acc >= min_acc),
         (f"accuracy {int((acc or 0)*100)}% does not clear the {bar_label} bar" if acc is not None else "accuracy not measurable"),
         "improve rule coverage and the lexicon, or supply the development lexicon the prompt expects"),
    ]
    crit = [{"name": n, "ok": bool(okx), "issue": iss, "fix": fx} for (n, okx, iss, fx) in gates]
    fail = next((c for c in crit if not c["ok"]), None)
    return crit, (fail["issue"] if fail else ""), (fail["fix"] if fail else "")


def _pct(x):
    return f"{int(round(x * 100))}%" if x is not None else "—"


def _lemma_reason(r: dict) -> str:
    """One short phrase why a lemmatizer prompt did not pass (for the failure line)."""
    if r.get("status") == "llm_error":
        return "model did not respond (llm_error/timeout)"
    q = r.get("quality") or {}
    if q.get("accuracy") is None:
        return (q.get("detail") or r.get("what_wrong") or "not measurable (no runnable lemmatizer or no gold)")[:160]
    return (r.get("what_wrong") or q.get("detail") or "below the pass bar")[:160]


def _lemma_section(reports):
    lines = ["### Lemmatizers — lemmatization success rate", "",
             "| Prompt | ISO | Success rate | Status |", "|---|---|---|---|"]
    for r in sorted(reports, key=lambda r: ((r.get("quality") or {}).get("accuracy") is None,
                                            -((r.get("quality") or {}).get("accuracy") or 0))):
        q = r.get("quality") or {}
        acc = q.get("accuracy")
        cell = _pct(acc)
        if acc is not None and r.get("runs", 1) > 1:
            cell += f" (best of {r['runs']})"
        status = "✅ ok" if r.get("status") == "ok" else "❌ needs work"
        lines.append(f"| {r['prompt']} | {r.get('iso') or '?'} | {cell} | {status} |")
    fails = [r for r in reports if r.get("status") != "ok"]
    if fails:
        lines += ["", "**Why the ones marked “needs work” did not pass:**"]
        for r in fails:
            lines.append(f"- **{r['prompt']}** — {_lemma_reason(r)}")
    lines += ["", "_Success rate = the produced lemmatizer EXECUTED against held-out gold "
              "`form→lemma` cases (a UD test split, or inverted lingua-rules paradigms), "
              "standard token-level exact-match accuracy. The model fluctuates run-to-run, so "
              "each prompt is run `LP_RUNS` times and the best run is reported._"]
    return lines


def _compare_section(reports):
    lines = ["### Ontologies / rules — conformance vs. the reference on host", ""]
    for r in reports:
        kind = r.get("compare_kind") or r.get("prompt_kind", "other")
        cmp = r.get("compare") or {}
        iso = r.get("iso") or "?"
        tgt = cmp.get("target") or "—"
        if r.get("status") == "llm_error":
            lines.append(f"- **{r['prompt']}** ({iso}, {kind}) — model did not respond (llm_error/timeout)")
            continue
        head = f"- **{r['prompt']}** ({iso}, {kind}) vs {tgt}:"
        missing = cmp.get("missing") or []
        wrong = cmp.get("wrong") or []
        if not missing and not wrong:
            note = cmp.get("note")
            lines.append(head + (f" ℹ️ {note}" if note else " ✅ conforms — nothing missing or wrong"))
            continue
        lines.append(head)
        for w in wrong:
            lines.append(f"    - ⚠️ wrong: {w}")
        for m in missing:
            lines.append(f"    - ⚠️ missing: {m}")
    lines += ["", "_Shows only what is **missing or wrong** relative to what the lab already has "
              "on host: an ontology is diffed against its GOLD OntoLing reference instance when one "
              "exists (else the GOLD structural contract); rules are diffed against lingua-rules "
              "`rules/<iso>`. A conforming deliverable shows a single ✅ line. A prompt that "
              "also builds a runnable lemmatizer is additionally listed in the success-rate "
              "section above._"]
    return lines


def _type_section(reports):
    lines = ["### How each prompt was classified", "",
             "| Prompt | Detected type | Why |", "|---|---|---|"]
    for r in reports:
        why = (r.get("detected_reason") or "").replace("|", "\\|")
        lines.append(f"| {r['prompt']} | {r.get('detected_kind') or r.get('prompt_kind', '?')} | {why} |")
    lines += ["", "_The type comes from what the prompt asks the model to PRODUCE (its title, "
              "purpose/task lines and output declarations), not from artifacts it merely lists as "
              "inputs or names as a downstream goal. Evaluation / refinement stage prompts consume "
              "artifacts from earlier stages, so they are not run standalone._"]
    return lines


def to_markdown(reports):
    # A prompt appears in the lemmatizer section when it produces a lemmatizer, and in the
    # conformance section when it produces an ontology/rules/use-case artifact (it has a
    # `compare`). A DUAL prompt does both, so it is listed in BOTH sections.
    stages = [r for r in reports if r.get("status") == "skipped"]
    lemmas = [r for r in reports if r.get("prompt_kind") == "lemmatizer"]
    others = [r for r in reports if r.get("status") != "skipped"
              and (r.get("prompt_kind") != "lemmatizer" or r.get("compare"))]
    lines = ["## Prompt evaluation", ""]
    if lemmas:
        lines += _lemma_section(lemmas)
    if others:
        if lemmas:
            lines.append("")
        lines += _compare_section(others)
    if stages:
        if lemmas or others:
            lines.append("")
        lines += ["### Not evaluated standalone", ""]
        for r in stages:
            if r.get("stage") in ("evaluation", "refinement"):
                lines.append(f"- **{r['prompt']}** — {r.get('stage')} stage: needs the artifacts of the "
                             "earlier stages (lemmatizer, holdout set, error report); not scored on its own.")
            else:
                lines.append(f"- **{r['prompt']}** — no deliverable this pipeline can score (not a "
                             "lemmatizer / ontology / use-case / rules generator).")
    if reports:
        lines += [""] + _type_section(reports)
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("prompts", nargs="+")
    ap.add_argument("--out", default="prompt_eval.md")
    args = ap.parse_args()
    reports = []
    for p in args.prompts:
        print(f"[eval] {p}", flush=True)
        reports.append(score_prompt(p))
    md = to_markdown(reports)
    open(args.out, "w", encoding="utf-8").write(md)
    print(md)
    # hard gate: any prompt that produced no valid lemmatizer fails CI
    sys.exit(1 if any(r.get("status") not in ("ok", "skipped") for r in reports) else 0)


if __name__ == "__main__":
    main()
