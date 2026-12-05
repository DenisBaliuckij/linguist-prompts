"""Restore only the two baseline packages and their labelled inputs from the published ZIPs."""
import argparse
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from score import LANGUAGES


def restore(archive_dir, lab):
    lab.mkdir(parents=True, exist_ok=False)
    with ZipFile(archive_dir / "inputs.zip") as inputs, ZipFile(archive_dir / "artifacts.zip") as artifacts:
        (lab / "dataset.json").write_bytes(inputs.read("data/manifest.json"))
        for iso, (name, _) in LANGUAGES.items():
            prefix = f"gpt-6.2-sol/base1/{iso}/"
            dest = lab / "runs" / prefix
            dest.mkdir(parents=True)
            for member in artifacts.namelist():
                if not member.startswith(prefix) or member.endswith("/"):
                    continue
                rel = PurePosixPath(member[len(prefix):])
                if rel.is_absolute() or ".." in rel.parts or "\\" in str(rel) or ":" in str(rel):
                    raise ValueError(f"Unexpected archive entry {member}")
                path = dest / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(artifacts.read(member))
            (dest / f"Onto{name.title()}.json").write_bytes(inputs.read(f"ontologies/base1/{iso}.json"))
            (dest / f"{name}-development.yaml").write_bytes(inputs.read(f"data/{iso}/dev.yaml"))
            old = lab / "evaluation-data" / iso
            old.mkdir(parents=True)
            for split in ("holdout", "holdout2"):
                (old / f"{split}.yaml").write_bytes(inputs.read(f"data/{iso}/{split}.yaml"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive_dir", type=Path)
    parser.add_argument("lab", type=Path)
    args = parser.parse_args()
    restore(args.archive_dir, args.lab)
