"""Run generation lint and the archived development-derived golden paradigm tests."""
import argparse
import json
from pathlib import Path

from lingua_rules.engine.lint import lint_language
from lingua_rules.engine.paradigm_tests import run_paradigm_tests


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("iso")
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rules, fixtures = (args.build / name for name in ("rules", "tests"))
    lang = args.iso + "_gen"
    issues = lint_language(rules, lang)
    rows = run_paradigm_tests(rules, fixtures, lang)
    report = dict(issues=[str(i) for i in issues], passed=sum(r.passed for r in rows),
                  fixtures=len(rows), failed=[str(r) for r in rows if not r.passed])
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
