"""Score the two archived stage-3 entry points. Run each build in its own process."""
import argparse
import csv
import hashlib
import os
from pathlib import Path
import sys
import unicodedata

import yaml


LANGUAGES = {
    "bre": ("breton", "BretonLemmatizer"),
    "quc": ("kiche", "KicheLemmatizer"),
}


def nfc(text):
    return unicodedata.normalize("NFC", text)


def hashes(directory):
    return {
        p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(directory.rglob("*"))
        if p.is_file() and p.suffix in {".yaml", ".json", ".py", ".lp"}
        and not any(part.startswith(".") for part in p.relative_to(directory).parts)
    }


def main():
    import importlib
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("iso", "build", "sample", "split", "revision", "output"):
        parser.add_argument(arg)
    parser.add_argument("--no-dev", action="store_true")
    args = parser.parse_args()
    build, sample, output = (Path(p).resolve() for p in (args.build, args.sample, args.output))
    name, class_name = LANGUAGES[args.iso]
    snapshot = hashes(build)
    sample_hash = hashlib.sha256(sample.read_bytes()).digest()
    system_dev = build / f"{name}-development.yaml"
    dev = yaml.safe_load(system_dev.read_bytes())["cases"]
    cases = yaml.safe_load(sample.read_bytes())["cases"]
    keys = [(r["sentence_id"], r["token_id"]) for r in cases]
    if len(set(keys)) != len(keys) or {r["sentence_id"] for r in dev} & {s for s, _ in keys}:
        raise ValueError("Duplicate sample key or sentence overlap with development")
    seen = {(nfc(r["form"]), r["upos"]) for r in dev}
    os.chdir(build)
    sys.path.insert(0, str(build))
    cls = getattr(importlib.import_module(f"{name}_lemmatizer"), class_name)
    output.parent.mkdir(exist_ok=True, parents=True)
    if args.no_dev:
        empty = output.with_suffix(".empty.yaml")
        empty.write_text("cases: []\n", encoding="utf-8")
        model = cls(dev_path=empty)
    else:
        model = cls()
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = None
        for case in cases:
            form, pos, feats, gold = (case[k] for k in ("form", "upos", "features", "lemma"))
            error = ""
            try:
                result = model.lemmatize(form, pos, feats)
                prediction = result.get("lemma") or ""
                if not isinstance(prediction, str):
                    raise ValueError("non-string lemma")
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                prediction, result = "", {}
            pred, expected = nfc(prediction), nfc(gold)
            row = dict(iso=args.iso, revision=args.revision, split=args.split,
                       mode="empty-dev" if args.no_dev else "full",
                       sentence_id=case["sentence_id"], token_id=case["token_id"],
                       form=form, upos=pos, features=feats, gold=gold, predicted=prediction,
                       exact=int(bool(pred) and pred == expected),
                       folded=int(bool(pred) and pred.casefold() == expected.casefold()),
                       unseen=int((nfc(form), pos) not in seen),
                       rule=result.get("rule", ""), confidence=result.get("confidence", ""),
                       reason=result.get("reason", ""), exception=error)
            if writer is None:
                writer = csv.DictWriter(stream, row)
                writer.writeheader()
            writer.writerow(row)
    if snapshot != hashes(build) or hashlib.sha256(sample.read_bytes()).digest() != sample_hash:
        raise RuntimeError("Inputs changed during scoring")


if __name__ == "__main__":
    main()
