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
return empty content).
"""
from __future__ import annotations
import argparse, ast, json, os, re, subprocess, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import eval_quality  # lemmatization-quality test: execute the produced lemmatizer
except Exception:  # noqa: BLE001
    eval_quality = None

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
        messages.append({"role": "assistant", "content": "```python\n"})
        body_obj.pop("reasoning_effort", None)
        body_obj.update(temperature=0, frequency_penalty=0.4, presence_penalty=0.2, stop=["\n```"])
    body = json.dumps(body_obj).encode()
    req = urllib.request.Request(LLM_URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    msg = d["choices"][0]["message"]
    if code_prefill:
        code = _salvage_python(msg.get("content") or "")
        if code:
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
    ud_dir = os.environ.get("LP_UD_GOLD", "")
    ud_file = os.path.join(ud_dir, iso + ".conllu") if ud_dir else ""
    if ud_file and os.path.exists(ud_file):
        try:
            gold = eval_quality.build_gold_from_ud(ud_file)
        except Exception:  # noqa: BLE001
            gold = []
        if gold:
            q = eval_quality.score_quality(code, gold)
            res.update(ran=q.get("ran", False), accuracy=q.get("accuracy"), n=q.get("n", 0),
                       detail=q.get("error") or f"{q.get('exact', 0)}/{q.get('n', 0)} exact on {len(gold)} UD gold cases")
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
    _attach_note(res, needs)
    return res


def score_prompt(path: str) -> dict:
    prompt_text = open(path, encoding="utf-8", errors="replace").read()
    iso = (ISO_HINT.search(prompt_text) or [None, None])[1]
    rep = {"prompt": os.path.basename(path), "iso": iso}
    # A lemmatizer-generation prompt gets the reasoning-model code-prefill recipe so the
    # model emits a runnable lemmatizer instead of burning the budget on reasoning; other
    # prompts (ontology / use-case templates) take the plain call.
    is_lemma = bool(re.search(r"lemmatiz|лемматиз", prompt_text, re.I))
    rep["prompt_kind"] = "lemmatizer" if is_lemma else "other"
    try:
        out = call_llm(prompt_text, code_prefill=is_lemma)
    except Exception as e:  # noqa: BLE001
        rep.update(status="llm_error", error=str(e)[:200]); return rep
    blocks = [b.strip() for b in CODE_BLOCK.findall(out) if b.strip()]
    rep["llm_chars"] = len(out)
    rep["lp_blocks"] = len(blocks)
    checks = [clingo_check(b) for b in blocks]
    parsed = sum(1 for ok, _ in checks if ok)
    rep["clingo_parsed"] = parsed
    rep["clingo_failed"] = sum(1 for ok, _ in checks if ok is False)
    rep["signals"] = rubric_signals(prompt_text)
    # use-case grounding: does lingua-rules already have this language's golden tests?
    rep["use_cases_available"] = bool(iso) and os.path.isdir(os.path.join(LINGUA_RULES, "rules", iso))
    # lingua-rules golden paradigm tests for this language, when present (grounding step).
    rep["lingua_rules"] = lingua_rules_tests(iso)
    # LLM-assisted testing: the LLM writes form->lemma cases + Clingo drivers, we run them.
    rep["test"] = test_lemmatizer(blocks, iso) if (blocks and rep["clingo_failed"] == 0) else \
        {"ran": False, "accuracy": None, "detail": "skipped (no valid lemmatizer)"}
    acc = rep["test"].get("accuracy")
    # NEW: lemmatization-QUALITY test -- execute the produced Python lemmatizer on gold.
    rep["quality"] = run_quality(out, iso)
    qacc = rep["quality"].get("accuracy")
    # PRIMARY criterion = the generated lemmatizer and its quality: the lemmatization
    # accuracy of the produced lemmatizer, measured by EXECUTING it (qacc), or, if only a
    # Clingo lemmatizer was produced, by the Clingo driver test (acc). Clingo validity and
    # rubric signals are secondary signals, not the metric.
    quality_acc = qacc if qacc is not None else acc
    rep["quality_acc"] = quality_acc
    # score out of 100: dominated by lemmatization accuracy (80); produced (10) + rubric (10).
    s = (10 if blocks else 0) + 10 * sum(rep["signals"].values()) // 4
    if quality_acc is not None:
        s += int(80 * quality_acc)
    elif blocks and rep["clingo_failed"] == 0:
        s += 40  # a valid lemmatizer we could not execute-test (no gold for this language)
    rep["score"] = s
    # gate: when we can measure the lemmatizer's accuracy, that is what decides pass/fail
    # (>= PROMPT_EVAL_MIN_ACCURACY; or simply "lemmatizes something" when no floor is set);
    # otherwise fall back to "produced a valid Clingo lemmatizer".
    min_acc = float(os.environ.get("PROMPT_EVAL_MIN_ACCURACY", "0") or 0)
    if quality_acc is not None:
        ok = quality_acc >= min_acc if min_acc > 0 else quality_acc > 0
    else:
        ok = bool(blocks) and rep["clingo_failed"] == 0
    rep["status"] = "ok" if ok else "needs_work"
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
    min_acc = float(os.environ.get("PROMPT_EVAL_MIN_ACCURACY", "0") or 0) or 0.5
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
        (f"lemmatizes correctly (>={int(min_acc*100)}%)", (acc is not None and acc >= min_acc),
         (f"accuracy {int((acc or 0)*100)}% is below the {int(min_acc*100)}% bar" if acc is not None else "accuracy not measurable"),
         "improve rule coverage and the lexicon, or supply the development lexicon the prompt expects"),
    ]
    crit = [{"name": n, "ok": bool(okx), "issue": iss, "fix": fx} for (n, okx, iss, fx) in gates]
    fail = next((c for c in crit if not c["ok"]), None)
    return crit, (fail["issue"] if fail else ""), (fail["fix"] if fail else "")


def to_markdown(reports):
    lines = ["## Prompt evaluation", "",
             "| Prompt | ISO | LP blocks | Clingo ok/fail | Rubric | Tests pass/total | Accuracy | Lemma acc | lingua-rules | Score | Status |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in reports:
        sig = sum(r.get("signals", {}).values()) if "signals" in r else 0
        t = r.get("test", {}) or {}
        tcell = f"{t.get('passed','-')}/{t.get('total','-')}" if t.get("ran") else "—"
        acc = t.get("accuracy")
        acell = f"{int(acc*100)}%" if acc is not None else "—"
        q = r.get("quality", {}) or {}
        qcell = f"{int(q['accuracy']*100)}%" if q.get("accuracy") is not None else "—"
        lr = r.get("lingua_rules", {}) or {}
        lrcell = ("pass" if lr.get("passed") else "fail") if lr.get("ran") else ("n/a" if not lr.get("available") else "—")
        lines.append(f"| {r['prompt']} | {r.get('iso') or '?'} | {r.get('lp_blocks','-')} | "
                     f"{r.get('clingo_parsed','-')}/{r.get('clingo_failed','-')} | {sig}/4 | "
                     f"{tcell} | {acell} | {qcell} | {lrcell} | {r.get('score','-')} | **{r.get('status','?')}** |")
    # per-prompt detail: LLM-test misses and lingua-rules outcomes
    detail = []
    for r in reports:
        if (r.get("test") or {}).get("detail"):
            detail.append(f"- **{r['prompt']}** (LLM test): {r['test']['detail']}")
        q = r.get("quality") or {}
        if q.get("detail"):
            detail.append(f"- **{r['prompt']}** (lemmatization quality): {q['detail']}")
        if r.get("status") != "ok" and r.get("what_wrong"):
            failed = next((c["name"] for c in (r.get("diagnosis") or []) if not c["ok"]), "?")
            detail.append(f"- **{r['prompt']}** — fails **{failed}**: {r['what_wrong']} → **fix:** {r['what_change']}")
        lr = r.get("lingua_rules") or {}
        if lr.get("ran"):
            detail.append(f"- **{r['prompt']}** (lingua-rules): {'passed' if lr['passed'] else 'FAILED'} — {lr.get('summary','')}")
    lines += ["", "_The primary criterion is the **generated lemmatizer and its quality**: **Lemma acc** "
              "EXECUTES the produced lemmatizer against gold `form→lemma` cases (built by inverting the "
              "lingua-rules golden paradigms for the language) and reports exact-match accuracy. It drives "
              "the score and the pass/fail gate. **Accuracy** is the older Clingo-only driver test (fallback "
              "when only a Clingo lemmatizer is produced); Clingo validity and rubric are secondary signals. "
              "The **lingua-rules** column runs that project's own golden tests for the language when covered "
              "(grounding, not a gate)._"]
    if detail:
        lines += ["", "### Details", *detail]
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
    sys.exit(1 if any(r.get("status") != "ok" for r in reports) else 0)


if __name__ == "__main__":
    main()
