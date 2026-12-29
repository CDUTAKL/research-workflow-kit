"""Exercise an upgrade using an actual historical skills tree, never a user's profile.

The previous checkout supplies files only. All code runs from the current checkout.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from install_skills import DRAW, files, ignored, inventory, verified_source

ROOT = Path(__file__).resolve().parents[1]


def check(previous: Path) -> None:
    lock = verified_source(ROOT)
    original = inventory(previous)
    if any(original[name]["version"] != "2.8.1" for name in DRAW):
        raise ValueError("this regression requires the pinned 2.8.1 pair")
    affected = {name for name, row in original.items() if row != lock["skills"].get(name)}
    if not set(DRAW) <= affected:
        raise ValueError("the fixture did not exercise both drawing upgrades")

    with tempfile.TemporaryDirectory(prefix="rwk-legacy-") as tmp:
        profile = Path(tmp) / "隔离 安装"
        target = profile / "skills"
        shutil.copytree(previous, target, symlinks=True, ignore=ignored)
        cmd = [sys.executable, "-B", str(ROOT / "install_skills.py"), "--skills-dir", str(target)]
        subprocess.run([*cmd, "--dry-run", "--overwrite"], check=True)
        if files(target) != files(previous) or list(profile.glob("rwk-backup-*")):
            raise ValueError("preflight changed the historical installation")
        subprocess.run([*cmd, "--overwrite"], check=True)
        subprocess.run([*cmd, "--check"], check=True)
        backups = list(profile.glob("rwk-backup-*"))
        if len(backups) != 1 or {f.name for f in backups[0].iterdir()} != affected:
            raise ValueError("backup did not contain precisely the upgraded skills")
        for name in sorted(affected):
            if files(backups[0] / name) != files(previous / name):
                raise ValueError(f"previous skill not preserved: {name}")
        if inventory(target) != lock["skills"]:
            raise ValueError("installed skills differ from the reviewed lock")
        print(f"Verified {len(original)} installed skills and {len(affected)} unchanged backups.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous-skills", type=Path, required=True)
    check(parser.parse_args().previous_skills.resolve(strict=True))
