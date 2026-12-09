"""Freeze both pairs, draw sentence-disjoint UD samples and run stage 4."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.metadata
import json
from pathlib import Path
import random
import subprocess
import sys

import yaml

from score import hashes, LANGUAGES


HERE = Path(__file__).resolve().parent
SEED = 20261205


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sample_tree(data, bare, excluded):
    sentences = []
    for filename in data["files"]:
        raw = subprocess.check_output(["git", "--git-dir", str(bare), "show",
                                       f"{data['commit']}:{filename}"]).decode("utf-8")
        for index, block in enumerate(raw.strip().split("\n\n"), start=1):
            sid = f"{filename}:{index}"
            if sid in excluded:
                continue
            rows = []
            for line in block.splitlines():
                c = line.split("\t")
                if len(c) != 10 or not c[0].isdigit():
                    continue
                if c[1] in {"", "_"} or c[2] in {"", "_"} or c[3] in {"PUNCT", "SYM", "X", "_", ""}:
                    continue
                rows.append(dict(sentence_id=sid, token_id=int(c[0]), form=c[1],
                                 lemma=c[2], upos=c[3], features=c[5]))
            if rows:
                sentences.append(rows)
    random.Random(SEED).shuffle(sentences)
    selected = []
    for rows in sentences:
        selected.extend(rows)
        if len(selected) >= 300:
            break
    if len(selected) < 300:
        raise ValueError("Too few independent tokens")
    return selected, len(sentences)


def execute(lab, work):
    dirs = {(iso, rev): (lab / "runs/gpt-6.2-sol/base1" if rev == "r0" else work / "r1") / iso
            for iso in LANGUAGES for rev in ("r0", "r1")}
    if not all(list(path.glob("*_lemmatizer.py")) for path in dirs.values()):
        raise ValueError("Both original and rebuilt packages are required")
    if (work / "protocol.json").exists():
        raise FileExistsError("Use a fresh output directory for a new experiment")
    frozen = {f"{iso}-{rev}": hashes(path) for (iso, rev), path in dirs.items()}
    dump(work / "frozen.json", frozen)
    metadata = {r["iso"]: r for r in json.loads((lab / "dataset.json").read_bytes())}
    protocol = dict(seed=SEED, python=sys.version, packages={
        name: importlib.metadata.version(name) for name in ("PyYAML", "clingo", "lingua-rules")}, languages={})
    commands = []
    for iso, (name, _) in LANGUAGES.items():
        item = metadata[iso]
        old = lab / "evaluation-data" / iso
        splits = dict(dev=dirs[iso, "r0"] / f"{name}-development.yaml",
                      holdout=old / "holdout.yaml", holdout2=old / "holdout2.yaml")
        excluded = set()
        for split, path in splits.items():
            contents = path.read_bytes()
            if hashlib.sha256(contents).hexdigest() != item["sha256"][split]:
                raise ValueError(f"{iso} {split} differs from published manifest")
            sentences = {r["sentence_id"] for r in yaml.safe_load(contents)["cases"]}
            if sentences & excluded:
                raise ValueError("Sentence overlap between archived splits")
            excluded.update(sentences)
        bare = lab / "upstream" / (item["treebank"] + ".git")
        rows, available = sample_tree(item, bare, excluded)
        blind = work / f"{iso}-blind.yaml"
        blind.write_text(yaml.safe_dump({"cases": rows}, allow_unicode=True, sort_keys=False),
                         encoding="utf-8", newline="\n")
        protocol["languages"][iso] = dict(treebank=item["url"], commit=item["commit"],
            files=item["files"], split_sha256=item["sha256"], excluded_sentences=len(excluded),
            available_sentences=available, selected_sentences=len({r["sentence_id"] for r in rows}),
            selected_tokens=len(rows), blind_sha256=hashlib.sha256(blind.read_bytes()).hexdigest())
        for rev in ("r0", "r1"):
            for split, sample in (("diagnostic", splits["holdout"]), ("blind", blind)):
                for mode in ("full", "empty-dev"):
                    destination = work / "scores" / f"{iso}-{rev}-{split}-{mode}.csv"
                    cmd = [sys.executable, "-B", str(HERE / "score.py"), iso, str(dirs[iso, rev]),
                           str(sample), split, rev, str(destination)]
                    commands.append(cmd + (["--no-dev"] if mode == "empty-dev" else []))
    dump(work / "protocol.json", protocol)
    # Each worker gets its own model instance. The two versions see identical token IDs.
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda command: subprocess.run(command, check=True), commands))
    for key, path in dirs.items():
        if hashes(path) != frozen["-".join(key)]:
            raise RuntimeError(f"Frozen build changed: {key}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("work", type=Path)
    ns = parser.parse_args()
    execute(ns.lab.resolve(), ns.work.resolve())
