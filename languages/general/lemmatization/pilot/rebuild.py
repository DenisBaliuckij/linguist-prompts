"""Rebuild stage 3 from its archived source recipes plus the stage-5 specification."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

from score import LANGUAGES
from verb_case import apply_verb_case, lowercase_verb_evidence


OPTIONS = {
    "bre": {"lexicon_policy", "unknown_adjectives", "inverse_mutation", "capitalization",
            "verb_rule_policy", "edit_condition", "candidate_spelling", "zero_ending"},
    "quc": {"lexicon_policy", "open_rules", "accent_candidates", "condition_edit", "use_edit_prefix"},
}


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Unexpected stage-3 source at {old!r}")
    return source.replace(old, new)


def regressions():
    rows = [dict(upos="VERB", form=f"Ab{i}", lemma=f"ab{i}") for i in range(5)]
    count = lowercase_verb_evidence(rows)
    if count != 5 or lowercase_verb_evidence(rows[:4]) or lowercase_verb_evidence(
            rows + [dict(upos="VERB", form="Cd", lemma="Cd")]):
        raise AssertionError("Invalid training evidence gate")
    default = dict(lemma="Ab", rule="edit_script", confidence="default", reason="example")
    checks = [
        (default, "Abc", "VERB", count, "ab"), (default, "Abc", "NOUN", count, "Ab"),
        (default, "Abc", "PROPN", count, "Ab"), (default, "ABC", "VERB", count, "Ab"),
        (default, "Abc", "VERB", 0, "Ab"),
        ({**default, "confidence": "exact"}, "Abc", "VERB", count, "Ab"),
        ({**default, "lemma": "AB"}, "Abc", "VERB", count, "AB"),
    ]
    for prediction, form, pos, n, expected in checks:
        if apply_verb_case(prediction, form, pos, n)["lemma"] != expected:
            raise AssertionError((form, pos, expected))


def build(iso, source, dest):
    name = LANGUAGES[iso][0]
    dest.mkdir(parents=True, exist_ok=False)
    for directory in ("rules", "tests"):
        (dest / directory).mkdir()
    extra = ["breton_conventions.py", "generate_breton_rules.py"] if iso == "bre" else ["build_kiche_rules.py"]
    files = [f"Onto{name.title()}.json", f"{name}-development.yaml", f"build_{name}_model.py", *extra]
    for filename in files:
        shutil.copyfile(source / filename, dest / filename)
    shutil.copyfile(Path(__file__).with_name("verb_case.py"), dest / "verb_case.py")
    entry = f"{name}_lemmatizer.py"
    code = (source / entry).read_text(encoding="utf-8")
    anchor, rows = ("        self.model = model\n        self.conventions = conventions", "cases") if iso == "bre" else (
        "        self.exact = defaultdict(Counter)", "rows")
    code = replace_once(code, anchor, f"        self.verb_case_evidence = lowercase_verb_evidence({rows})\n" + anchor)
    signature = '    def lemmatize(self, form: str, upos: str, features: str = "_") -> dict[str, str]:'
    code = replace_once(code, signature, signature + """
        base = self._analyze_token(form, upos, features)
        return apply_verb_case(base, form, upos, self.verb_case_evidence)

""" + signature.replace("def lemmatize", "def _analyze_token"))
    code = replace_once(code, "from collections import Counter, defaultdict",
                        "from verb_case import apply_verb_case, lowercase_verb_evidence\n"
                        "from collections import Counter, defaultdict")
    (dest / entry).write_text(code, encoding="utf-8", newline="\n")
    config = f"{name}-lemma-conventions.json"
    prior = json.loads((source / config).read_bytes())
    settings = {key: prior[key] for key in sorted(OPTIONS[iso]) if key in prior}
    (dest / config).write_text(json.dumps(settings), encoding="utf-8")

    def run(*cmd):
        subprocess.run([sys.executable, "-B", *cmd], cwd=dest, check=True)

    run(f"build_{name}_model.py")
    if iso == "bre":
        run("-c", """
from pathlib import Path
from breton_conventions import read_json, read_cases, learn_conventions, lexicon_files
from build_breton_model import write_json
model = read_json('breton-computational-model.json')
path = Path('breton-lemma-conventions.json')
derived = learn_conventions(read_cases('breton-development.yaml'), model, lexicon_files(model, Path('.')))
write_json(path, {**derived, **read_json(path)})
""")
        run("generate_breton_rules.py")
    else:
        run("build_kiche_rules.py", "--learn", "--fixtures")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("iso", choices=LANGUAGES)
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    regressions()
    build(args.iso, args.source.resolve(), args.dest.resolve())
