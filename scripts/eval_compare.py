"""Compare a prompt-produced ONTOLOGY (JSON) or RULE SET (.lp) to the reference that
already exists on host, and report ONLY what is wrong or missing.

Why this module: ontology / use-case / rules prompts are NOT lemmatizers, so the
lemmatization-accuracy metric does not apply to them. For these the useful signal is a
conformance diff against what the lab already has on host:

  * ONTOLOGY (building_ontology*, GOLD OntoLing style): compare to a reference ontology
    INSTANCE for the same language when one exists in the repo/on host
    (languages/<lang>/*.json with meta.iso_code), otherwise to the GOLD OntoLing
    structural contract (building_ontology.md: required top-level modules, meta fields,
    no GOLD_ node at top level, valid JSON, 2500-5000 lines). Report only the checklist
    items that FAIL and the reference modules/nodes that are MISSING.

  * RULES (lingua-rules .lp): compare to lingua-rules rules/<iso> on host. Report the
    reference rule files / predicate heads the produced rules do NOT cover.

Every function fails soft (never raises); a comparison returns a dict the report renders
as a short "missing / wrong" bullet list, nothing else.
"""
from __future__ import annotations
import glob
import json
import os
import re

# GOLD OntoLing structural contract (building_ontology.md STRUCTURAL/VALIDATION rules).
GOLD_TOP_MODULES = ["Core_Foundations", "Phonetics_and_Phonology", "Morphology",
                    "Syntax", "Semantics", "Interfaces_and_Integration",
                    "Relations_and_Properties"]
META_REQUIRED = ["title", "version", "description", "sources", "language_name",
                 "iso_code", "classification", "gold_base_uri"]
ONTO_MIN_LINES, ONTO_MAX_LINES = 2500, 5000

_JSON_BLOCK = re.compile(r"```(?:json)?[ \t]*\n(.*?)```", re.DOTALL)
_LP_BLOCK = re.compile(r"```(?:clingo|prolog|lp|asp|lparse)?[ \t]*\n(.*?)```", re.DOTALL)


# --- extraction ------------------------------------------------------------------
def extract_json(text: str):
    """Return (obj, raw_text) for the largest JSON object in the model output, or
    (None, '') if nothing parses. Tries fenced ```json blocks first, then the largest
    brace-balanced span."""
    cands = []
    for m in _JSON_BLOCK.findall(text or ""):
        cands.append(m.strip())
    # whole-text / brace span fallback
    t = text or ""
    start = t.find("{")
    if start >= 0:
        depth = 0
        for i in range(start, len(t)):
            if t[i] == "{":
                depth += 1
            elif t[i] == "}":
                depth -= 1
                if depth == 0:
                    cands.append(t[start:i + 1])
                    break
    best, best_raw = None, ""
    for c in sorted(cands, key=len, reverse=True):
        try:
            obj = json.loads(c)
            if isinstance(obj, dict):
                return obj, c
        except Exception:  # noqa: BLE001
            continue
    return best, best_raw


def extract_lp_blocks(text: str):
    return [b.strip() for b in _LP_BLOCK.findall(text or "") if b.strip()]


# --- reference lookup ------------------------------------------------------------
# The reference ontologies the lab already has live BOTH in the repo (languages/*/*.json)
# and on corpus-host under ~/unilemma-lab/ontologies/files (the GOLD base OntoLing.json +
# per-language gold instances like OntoKon.json). LP_ONTO_REFS (os.pathsep-separated dirs)
# overrides/extends the host default. All lookups fail soft when a dir is absent.
def _reference_dirs():
    dirs = [d.strip() for d in os.environ.get("LP_ONTO_REFS", "").split(os.pathsep) if d.strip()]
    dirs.append("~/unilemma-lab/ontologies/files")
    return [p for p in (os.path.expanduser(d) for d in dirs) if os.path.isdir(p)]


def _iter_reference_jsons(repo_root: str):
    paths = list(glob.glob(os.path.join(repo_root, "languages", "*", "*.json")))
    for d in _reference_dirs():
        paths += glob.glob(os.path.join(d, "*.json"))
    seen, out = set(), []
    for p in paths:
        ap = os.path.abspath(p)
        if ap not in seen:
            seen.add(ap); out.append(p)
    return sorted(out)


def _load_json(path):
    try:
        obj = json.load(open(path, encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:  # noqa: BLE001
        return None


def find_reference_ontology(iso: str, repo_root: str, exclude: str = ""):
    """Find an existing ontology INSTANCE for `iso` (meta.iso_code == iso), in the repo or
    on host. Returns (path, obj) or (None, None)."""
    if not iso:
        return None, None
    for path in _iter_reference_jsons(repo_root):
        if exclude and os.path.abspath(path) == os.path.abspath(exclude):
            continue
        obj = _load_json(path)
        if obj and str(obj.get("meta", {}).get("iso_code", "")).lower() == iso.lower():
            return path, obj
    return None, None


def find_gold_template(repo_root: str):
    """Find the GOLD OntoLing TEMPLATE (the general ontology of human language, e.g.
    ontologies/files/OntoLing.json) — a reference ontology with GOLD modules but NO
    per-language iso_code. Returns (path, obj) or (None, None)."""
    for path in _iter_reference_jsons(repo_root):
        base = os.path.basename(path).lower()
        obj = _load_json(path)
        if not obj:
            continue
        is_template_name = "ontoling" in base or "gold" in base
        no_iso = not obj.get("meta", {}).get("iso_code")
        has_gold_modules = any(m in obj for m in GOLD_TOP_MODULES)
        if has_gold_modules and (is_template_name or no_iso):
            return path, obj
    return None, None


def _content_modules(obj: dict):
    return [k for k in obj.keys() if k != "meta" and not k.startswith("GOLD_")]


def _node_names(obj, depth=2):
    """Collect dict keys down to `depth` levels (the structural node names)."""
    names = set()
    def walk(o, d):
        if d < 0 or not isinstance(o, dict):
            return
        for k, v in o.items():
            names.add(k)
            if d > 0:
                walk(v, d - 1)
    walk(obj, depth)
    return names


# --- ontology comparison ---------------------------------------------------------
def compare_ontology(text: str, iso: str, repo_root: str, apply_gold_contract: bool = True):
    """Diff a produced ontology against the host reference / GOLD contract.
    Returns {kind, target, missing[], wrong[], ok}. apply_gold_contract=False (e.g. for a
    use-case deliverable) skips the GOLD-specific module/meta/length checks and compares
    only validity + structure against a reference instance when one exists."""
    res = {"kind": "ontology" if apply_gold_contract else "structured deliverable",
           "target": "", "missing": [], "wrong": [], "ok": False}
    obj, raw = extract_json(text)
    if obj is None:
        res["wrong"].append("output is not valid JSON (no parseable object found)")
        return res
    nlines = raw.count("\n") + 1
    if apply_gold_contract:
        # structural contract checks (building_ontology.md VALIDATION/ANTI-PATTERNS)
        gold_at_top = [k for k in obj.keys() if k.startswith("GOLD_")]
        if gold_at_top:
            res["wrong"].append(f"GOLD_ node(s) left at top level: {', '.join(gold_at_top[:6])}")
        if "meta" not in obj:
            res["missing"].append("meta block")
        else:
            miss_meta = [k for k in META_REQUIRED if k not in obj["meta"]]
            if miss_meta:
                res["missing"].append("meta fields: " + ", ".join(miss_meta))

    ref_path, ref = find_reference_ontology(iso, repo_root)
    if ref is not None:
        res["target"] = f"reference ontology {os.path.relpath(ref_path, repo_root)}"
        # modules the reference HAS (with data) but the produced ontology dropped
        ref_mods = set(_content_modules(ref))
        gen_mods = set(_content_modules(obj))
        miss_mods = sorted(ref_mods - gen_mods)
        if miss_mods:
            res["missing"].append("top-level modules: " + ", ".join(miss_mods))
        # node coverage at the top 2 levels (report count + a few examples, not a wall)
        ref_nodes = _node_names(ref, depth=2)
        gen_nodes = _node_names(obj, depth=2)
        miss_nodes = sorted(ref_nodes - gen_nodes)
        if miss_nodes:
            head = ", ".join(miss_nodes[:12])
            more = f" (+{len(miss_nodes) - 12} more)" if len(miss_nodes) > 12 else ""
            res["missing"].append(f"{len(miss_nodes)} reference nodes: {head}{more}")
        # gross size shortfall vs reference
        try:
            ref_lines = len(json.dumps(ref, ensure_ascii=False, indent=2).split("\n"))
            if ref_lines and nlines < 0.5 * ref_lines:
                res["wrong"].append(f"~{int(100*nlines/ref_lines)}% the size of the reference "
                                    f"({nlines} vs {ref_lines} lines) — likely dropped content")
        except Exception:  # noqa: BLE001
            pass
    elif apply_gold_contract:
        tmpl_path, tmpl = find_gold_template(repo_root)
        if tmpl is not None:
            # diff against the real GOLD OntoLing template on host
            res["target"] = f"GOLD OntoLing template {os.path.basename(tmpl_path)}"
            miss_mods = sorted(set(_content_modules(tmpl)) - set(_content_modules(obj)))
            if miss_mods:
                res["missing"].append("GOLD modules: " + ", ".join(miss_mods))
            miss_nodes = sorted(_node_names(tmpl, depth=1) - _node_names(obj, depth=1))
            if miss_nodes:
                head = ", ".join(miss_nodes[:12])
                more = f" (+{len(miss_nodes) - 12} more)" if len(miss_nodes) > 12 else ""
                res["missing"].append(f"{len(miss_nodes)} GOLD template node(s): {head}{more}")
        else:
            res["target"] = "GOLD OntoLing structural contract (no template/reference on host)"
            present_mods = [m for m in GOLD_TOP_MODULES if m in obj]
            if not present_mods:
                res["missing"].append("all GOLD content modules (none of "
                                      + "/".join(GOLD_TOP_MODULES[:4]) + "… present)")
        # absolute length contract only applies when there is no reference to size against
        if nlines < ONTO_MIN_LINES:
            res["wrong"].append(f"too short: {nlines} lines (< {ONTO_MIN_LINES} — likely lost information/truncated)")
        elif nlines > ONTO_MAX_LINES:
            res["wrong"].append(f"too long: {nlines} lines (> {ONTO_MAX_LINES})")
    else:
        res["target"] = "valid JSON only (no reference deliverable on host to diff against)"
    res["ok"] = not res["missing"] and not res["wrong"]
    return res


# --- rules comparison ------------------------------------------------------------
_PRED_HEAD = re.compile(r"(?m)^\s*([a-z][A-Za-z0-9_]*)\s*(?:\(|:-|\.)")


def _predicate_heads(lp_text: str):
    return set(_PRED_HEAD.findall(lp_text or ""))


def compare_rules(text: str, iso: str, lingua_root: str):
    """Diff produced Clingo rules against lingua-rules rules/<iso>.
    Returns {kind, target, missing[], wrong[], ok}."""
    res = {"kind": "rules", "target": "", "missing": [], "wrong": [], "note": "", "ok": False}
    blocks = extract_lp_blocks(text)
    if not blocks:
        res["wrong"].append("no Clingo/.lp rule block produced")
        return res
    gen_heads = set()
    for b in blocks:
        gen_heads |= _predicate_heads(b)
    rules_dir = os.path.join(lingua_root, "rules", iso or "")
    if not iso or not os.path.isdir(rules_dir):
        res["target"] = "lingua-rules"
        res["ok"] = True  # produced rules but nothing to diff against — report-only
        res["note"] = f"produced rules, but lingua-rules has no rules/{iso or '?'} on host to diff against"
        return res
    res["target"] = f"lingua-rules rules/{iso}"
    ref_heads, ref_files = set(), []
    for f in sorted(glob.glob(os.path.join(rules_dir, "*.lp"))):
        ref_files.append(os.path.basename(f))
        try:
            ref_heads |= _predicate_heads(open(f, encoding="utf-8").read())
        except Exception:  # noqa: BLE001
            continue
    miss = sorted(ref_heads - gen_heads)
    if miss:
        head = ", ".join(miss[:15])
        more = f" (+{len(miss) - 15} more)" if len(miss) > 15 else ""
        res["missing"].append(f"{len(miss)} reference predicate(s): {head}{more}")
    res["ok"] = not res["missing"] and not res["wrong"]
    return res


def classify(prompt_basename: str, prompt_text: str):
    """'ontology' | 'rules' | 'usecases' | None for a non-lemmatizer prompt."""
    b = (prompt_basename or "").lower()
    t = (prompt_text or "").lower()
    if "ontolog" in b or "ontolog" in t[:600] or "gold ontoling" in t:
        return "ontology"
    if "use-case" in b or "use case" in b or "usecase" in b or "юзкейс" in t or "use-cases" in t[:400]:
        return "usecases"
    if re.search(r"\.lp\b|clingo|lingua-rules|lingrules|grammar rule", t):
        return "rules"
    return None
