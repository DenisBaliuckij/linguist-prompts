"""Verify paired rows and write the stage-4 breakdowns for review."""
from collections import defaultdict
import csv
import json
from pathlib import Path
import sys

from score import LANGUAGES, nfc


def fraction(rows, field="exact"):
    correct = sum(int(r[field]) for r in rows)
    return f"{correct}/{len(rows)} ({100 * correct / len(rows):.2f}%)" if rows else "0/0 (—)"


def cell(value):
    return str(value).replace("|", "&#124;").replace("\n", " ")


def error_group(row):
    if row["exception"]:
        return "runtime exception"
    if row["folded"] == "1":
        return "case difference only"
    if row["rule"] == "development":
        return "development lookup disagrees with gold"
    if row["confidence"] == "ambiguous":
        return "analyzer reports ambiguity"
    if row["rule"] == "edit_script":
        return "edit-script output disagrees with gold"
    return "other / cause unresolved"


def report(work):
    lines = ["# Token accuracy by split and revision", "",
             "Primary score uses NFC exact match. Folded uses NFC and casefold. "
             "Unseen means the NFC (form, UPOS) pair is absent from the archived development file. "
             "Morphological feature groups overlap. Error labels describe observed outputs.", ""]
    paired = []
    for iso in LANGUAGES:
        for split in ("diagnostic", "blind"):
            for mode in ("full", "empty-dev"):
                pair = []
                for rev in ("r0", "r1"):
                    path = work / "scores" / f"{iso}-{rev}-{split}-{mode}.csv"
                    with path.open(encoding="utf-8", newline="") as stream:
                        rows = list(csv.DictReader(stream))
                    pair.append(rows)
                    for row in rows:
                        pred, gold = nfc(row["predicted"]), nfc(row["gold"])
                        assert (iso, split, rev, mode) == tuple(row[k] for k in ("iso", "split", "revision", "mode"))
                        assert int(row["exact"]) == (bool(pred) and pred == gold)
                        assert int(row["folded"]) == (bool(pred) and pred.casefold() == gold.casefold())
                    lines += [f"## {iso} · {split} · {mode} · {rev}", "",
                              f"Exact {fraction(rows)}. Folded {fraction(rows, 'folded')}.", "",
                              "| Group | Value | Exact |", "|---|---|---:|"]
                    groups = defaultdict(list)
                    for row in rows:
                        for key in ("upos", "unseen", "confidence", "rule"):
                            groups[key, row[key]].append(row)
                        for feature in row["features"].split("|"):
                            groups["feature", feature].append(row)
                    for (category, value), group in sorted(groups.items()):
                        lines.append(f"| {category} | {cell(value)} | {fraction(group)} |")
                    errors = [r for r in rows if r["exact"] == "0"]
                    counts = defaultdict(int)
                    for row in errors:
                        counts[error_group(row)] += 1
                    lines += ["", f"Exceptions: {sum(bool(r['exception']) for r in rows)}. "
                              + ", ".join(f"{key}: {n}" for key, n in sorted(counts.items())) + ".", "",
                              "| Sentence/token | Form | Prediction | Gold | Evidence |",
                              "|---|---|---|---|---|"]
                    for r in errors[:20]:
                        lines.append("| " + " | ".join(map(cell, [f"{r['sentence_id']}/{r['token_id']}",
                            r["form"], r["predicted"], r["gold"], error_group(r)])) + " |")
                    lines.append("")
                first, second = pair
                cols = ("sentence_id", "token_id", "form", "upos", "features", "gold", "unseen")
                def keys(rows):
                    return [tuple(r[k] for k in cols) for r in rows]
                assert keys(first) == keys(second)
                assert len({(r["sentence_id"], r["token_id"]) for r in first}) == len(first)
                changes = [int(b["exact"]) - int(a["exact"]) for a, b in zip(first, second)]
                k0, k1 = (sum(int(r["exact"]) for r in part) for part in pair)
                assert k1 - k0 == changes.count(1) - changes.count(-1)
                paired.append(dict(iso=iso, split=split, mode=mode, n=len(first), r0=k0, r1=k1,
                    fixed=changes.count(1), regressed=changes.count(-1),
                    stayed_correct=k0-changes.count(-1), stayed_wrong=len(first)-k0-changes.count(1),
                    delta_pp=round(100*(k1-k0)/len(first), 4)))
    (work / "breakdowns.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
    (work / "paired.json").write_text(json.dumps(paired, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    report(Path(sys.argv[1]))
