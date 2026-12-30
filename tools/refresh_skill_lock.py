"""Record a reviewed release after checking both vendored drawing skills against Git."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from install_skills import DRAW, LOCK, files, inventory

# These files are maintained by the research kit for standalone npm installs.
# All other upstream files, including the executable scripts, must be byte-identical.
LOCAL = {"skills/drawio/scripts/package.json"}
EXTENSIONS = {
    "skills/drawio/" + filename
    for filename in (
        "assets/icons/registry.json",
        "references/docs/drawio-aesthetic-guide.md",
        "references/docs/examples.md",
        "references/docs/imagegen-reference-brief.md",
        "scripts/icons/search-catalog.js",
        "scripts/icons/validate-catalog.js",
        "scripts/layout/auto-layout.js",
        "scripts/package-lock.json",
        "scripts/qa/validate-typography-contrast.js",
    )
}


def compare_drawing(root: Path, repo: Path, sha: str) -> None:
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("supply a full commit ID")

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args])

    if git("rev-parse", "--verify", f"{sha}^{{commit}}").decode().strip() != sha:
        raise ValueError("the drawing revision must be a commit")
    for name in DRAW:
        prefix = f"skills/{name}/"
        entries = git("ls-tree", "-rz", sha, "--", prefix).decode().split("\0")
        if not any(row.endswith("\t" + prefix + "SKILL.md") for row in entries):
            raise ValueError(f"missing upstream skill: {name}")
        upstream = {row.split("\t", 1)[1] for row in entries if row}
        local = {prefix + name for name in files(root / "skills" / name)}
        unexpected = local - upstream - EXTENSIONS
        if unexpected or upstream - local:
            raise ValueError(f"unreviewed drawing file set: {sorted(unexpected | (upstream - local))}")
        for row in filter(None, entries):
            header, rel = row.split("\t", 1)
            mode, kind, oid = header.split()
            if mode not in {"100644", "100755"} or kind != "blob" or not rel.startswith(prefix):
                raise ValueError(f"unexpected upstream entry: {rel}")
            if rel in LOCAL:
                continue
            file = root / rel
            if not file.is_file() or git("hash-object", "--no-filters", str(file)).decode().strip() != oid:
                raise ValueError(f"upstream mismatch: {rel}")


def refresh(root: Path, repo: Path, sha: str, remember: bool):
    path = root / LOCK
    lock = json.loads(path.read_text(encoding="utf-8"))
    current = inventory(root / "skills")
    compare_drawing(root, repo, sha)
    if remember:
        history = lock.setdefault("previous", {})
        for name, row in lock["skills"].items():
            if name in current and row != current[name]:
                history[name] = sorted(set(history.get(name, [])) | {row["sha256"]})
    lock["drawing"] = {"repository": "CDUTAKL/drawio-skills", "commit": sha}
    lock["skills"] = current
    path.write_text(json.dumps(lock, sort_keys=True, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drawing-repo", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--remember-previous", action="store_true", help="Allow automatic upgrades from the old lock.")
    args = parser.parse_args()
    refresh(Path(__file__).resolve().parents[1], args.drawing_repo, args.commit, args.remember_previous)
