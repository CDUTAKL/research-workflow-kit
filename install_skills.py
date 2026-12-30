"""Install a verified skill set. Inspect the entire plan before changing any directory."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

DRAW = ("drawio", "drawio-academic-skills")
IGNORE = {".git", ".venv", "__pycache__", ".DS_Store", ".pytest_cache", ".ruff_cache", "node_modules"}
LOCK = "skills.lock.json"
VERSION = re.compile(r"""(?m)^version:[ \t]*["']?(\d+\.\d+\.\d+)["']?[ \t]*$""")


def default_codex_skills_dir() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser() / "skills"


def linked(path: Path) -> bool:
    if path.is_symlink():
        return True
    # On older Windows versions Path.is_junction is unavailable.
    if os.name == "nt" and path.exists():
        return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return False


def ignored(_folder, names):
    return {n for n in names if n in IGNORE or n.endswith(".pyc")}


def files(folder: Path) -> dict[str, str]:
    """Never traverse a linked skill or a linked file, including dangling links."""
    if linked(folder) or not folder.is_dir():
        raise ValueError(f"expected a real directory: {folder}")
    result = {}
    for base, dirs, names in os.walk(folder, onerror=raise_error):
        dirs[:] = [d for d in dirs if d not in IGNORE]
        skipped = ignored(base, names)
        names = [n for n in names if n not in skipped]
        for name in dirs + names:
            item = Path(base) / name
            if linked(item):
                raise ValueError(f"link requires review: {item}")
        for name in names:
            item = Path(base) / name
            if not item.is_file():
                raise ValueError(f"not a regular file: {item}")
            result[item.relative_to(folder).as_posix()] = hashlib.sha256(item.read_bytes()).hexdigest()
    return result


def raise_error(error):
    raise error


def fingerprint(data: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def version(folder: Path) -> str:
    header = (folder / "SKILL.md").read_text(encoding="utf-8-sig").split("---", 2)
    found = VERSION.findall(header[1]) if len(header) == 3 and not header[0].strip() else []
    if len(found) != 1:
        raise ValueError(f"ambiguous or unsupported drawing version: {folder.name}")
    return found[0]


def declared_name(path: Path) -> str:
    with path.open(encoding="utf-8-sig", errors="replace") as handle:
        header = handle.read(16384).split("---", 2)
    if len(header) != 3 or header[0].strip():
        return ""
    found = re.findall(r"^name:[ \t]*(.+)$", header[1], re.MULTILINE)
    return found[0].strip().strip(chr(34) + chr(39)) if len(found) == 1 else ""


def check_duplicates(target: Path, managed) -> None:
    if not target.exists():
        return
    for folder, dirs, names in os.walk(target, onerror=raise_error):
        here = Path(folder)
        dirs[:] = [d for d in dirs if d not in IGNORE and not linked(here / d)]
        path = here / "SKILL.md"
        if "SKILL.md" in names and not linked(path):
            name = declared_name(path)
            if name in managed and here != target / name:
                raise ValueError(f"duplicate skill {name}: {here}")


def inventory(source: Path):
    if linked(source):
        raise ValueError(f"refusing linked skill root: {source}")
    rows = {}
    for entry in sorted(source.iterdir()):
        if entry.name in IGNORE:
            continue
        if linked(entry) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", entry.name):
            raise ValueError(f"unexpected skill entry: {entry}")
        data = files(entry)
        if "SKILL.md" not in data or any(p.endswith("/SKILL.md") for p in data):
            raise ValueError(f"missing or nested SKILL.md: {entry.name}")
        if declared_name(entry / "SKILL.md") != entry.name:
            raise ValueError(f"declared name does not match directory: {entry.name}")
        row = {"files": len(data), "sha256": fingerprint(data)}
        if entry.name in DRAW:
            row["version"] = version(entry)
            evaluations = json.loads((entry / "evals" / "evals.json").read_text(encoding="utf-8"))
            if evaluations.get("version") != row["version"]:
                raise ValueError(f"manifest/evaluation version mismatch: {entry.name}")
        rows[entry.name] = row
    if not all(n in rows for n in DRAW) or rows[DRAW[0]]["version"] != rows[DRAW[1]]["version"]:
        raise ValueError("drawing base and overlay must be present at the same version")
    return rows


def verified_source(root: Path):
    lock = json.loads((root / LOCK).read_text(encoding="utf-8"))
    if lock.get("schema") != 1 or inventory(root / "skills") != lock.get("skills"):
        raise ValueError("source differs from skills.lock.json; review the bundle before installing")
    return lock


@dataclass(frozen=True)
class InstallationPlan:
    source: Path
    destination: Path
    lock: dict
    actions: dict


def plan(root: Path, target: Path, overwrite: bool, *, research_only: bool = False):
    """Only recognized, intact previous releases are eligible for replacement."""
    lock = verified_source(root)
    source = (root / "skills").resolve()
    if linked(target) or (target.exists() and not target.is_dir()):
        raise ValueError(f"refusing target: {target}")
    target = target.resolve()
    if target == source or source in target.parents or target in source.parents:
        raise ValueError("source and target must not overlap")
    actions = {}
    for name, expected in lock["skills"].items():
        if research_only and name in DRAW:
            continue
        dst = target / name
        if linked(dst):
            raise ValueError(f"refusing linked skill: {name}")
        if not dst.exists():
            actions[name] = ("install", None)
            continue
        data = files(dst)
        if any(p.endswith("/SKILL.md") for p in data):
            raise ValueError(f"duplicate nested skill entry point in {name}; archive it separately")
        digest = fingerprint(data)
        if digest == expected["sha256"]:
            actions[name] = ("identical", digest)
            continue
        if name in DRAW:
            local = tuple(map(int, version(dst).split(".")))
            wanted = tuple(map(int, expected["version"].split(".")))
            if local > wanted:
                actions[name] = ("blocked: newer drawing version", digest)
                continue
        source_files = files(source / name)
        extra = set(data) - set(source_files)
        if extra and all(data.get(k) == v for k, v in source_files.items()):
            actions[name] = (f"extra files preserved ({len(extra)})", digest)
        elif not overwrite:
            actions[name] = ("skip existing", digest)
        elif digest in lock.get("previous", {}).get(name, []):
            if any(set(dirs) & {".git", ".venv"} or ".git" in filenames for _, dirs, filenames in os.walk(dst)):
                actions[name] = ("blocked: embedded checkout or environment", digest)
            else:
                actions[name] = ("upgrade", digest)
        else:
            actions[name] = ("blocked: unrecognized local changes", digest)
    check_duplicates(target, actions)
    pair = [actions[name][0] for name in DRAW if name in actions]
    if any(a in {"install", "upgrade"} for a in pair) and any(
        a == "skip existing" or a.startswith("blocked") for a in pair
    ):
        raise ValueError("drawing pair would be split; resolve both installed versions together")
    if pair:
        effective = {
            lock["skills"][n]["version"] if actions[n][0] in {"install", "upgrade"} else version(target / n)
            for n in DRAW
        }
        if len(effective) != 1:
            raise ValueError("drawing pair version mismatch; resolve both skills together")
    return InstallationPlan(source, target, lock, actions)


def check_snapshot(prepared: InstallationPlan, updated=()):
    """Untouched siblings are also part of the transaction."""
    check_duplicates(prepared.destination, prepared.actions)
    for name, (_, prior) in prepared.actions.items():
        dst = prepared.destination / name
        wanted = prepared.lock["skills"][name]["sha256"] if name in updated else prior
        if linked(dst) or (fingerprint(files(dst)) if dst.exists() else None) != wanted:
            raise ValueError(f"destination changed during installation: {name}")


def apply(root: Path, target: Path, prepared: InstallationPlan) -> None:
    """Stage and validate first. Move old trees outside discovery, then swap in place."""
    if target.resolve() != prepared.destination or linked(target) or (root / "skills").resolve() != prepared.source:
        raise ValueError("installation paths changed after preflight")
    if verified_source(root) != prepared.lock:
        raise ValueError("source lock changed after preflight")
    actions = prepared.actions
    pending = [n for n, (status, _) in actions.items() if status in {"install", "upgrade"}]
    if any(status.startswith("blocked") for status, _ in actions.values()):
        raise ValueError("refusing a partially blocked plan")
    if not pending:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".rwk-stage-", dir=target.parent) as temp:
        stage = Path(temp)
        locked = prepared.lock["skills"]
        for name in pending:
            shutil.copytree(root / "skills" / name, stage / name, symlinks=True, ignore=ignored)
            if fingerprint(files(stage / name)) != locked[name]["sha256"]:
                raise ValueError(f"source changed during staging: {name}")
        if linked(target) or target.resolve() != prepared.destination:
            raise ValueError("target changed before installation")
        check_snapshot(prepared)
        target.mkdir(exist_ok=True)
        backup = None
        changed = []
        try:
            for name in pending:
                dst = target / name
                prior = actions[name][1]
                if linked(dst) or (fingerprint(files(dst)) if dst.exists() else None) != prior:
                    raise ValueError(f"destination changed during installation: {name}")
                old = None
                if prior:
                    if backup is None:
                        backup = Path(tempfile.mkdtemp(prefix="rwk-backup-", dir=target.parent))
                        print(f"backup: {backup}")
                    old = backup / name
                    if any("node_modules" in dirs for _, dirs, _ in os.walk(dst)):
                        print(
                            f"{name}: runtime dependencies remain in the backup; reinstall them with npm ci if needed."
                        )
                    os.replace(dst, old)
                changed.append((dst, old))
                os.replace(stage / name, dst)
                if fingerprint(files(dst)) != locked[name]["sha256"]:
                    raise ValueError(f"installed files did not verify: {name}")
            check_snapshot(prepared, pending)
        except BaseException as exc:
            failures = []
            recovery = None
            for dst, old in reversed(changed):
                try:
                    if linked(target) or target.resolve() != prepared.destination:
                        raise OSError("destination root changed during rollback")
                    if dst.exists() or linked(dst):
                        # A live editor or dependency installer may have written even to an
                        # ignored file. Never put an exposed tree back under temporary cleanup.
                        if recovery is None:
                            recovery = Path(tempfile.mkdtemp(prefix="rwk-recovery-", dir=target.parent))
                            print(f"interrupted install retained for review: {recovery}", file=sys.stderr)
                        os.replace(dst, recovery / dst.name)
                    if old is not None:
                        os.replace(old, dst)
                except OSError as error:
                    failures.append(f"{dst} (backup {old}): {error}")
            if failures:
                raise OSError("rollback incomplete: " + " | ".join(failures)) from exc
            raise


def project_gaps(source: Path, project: Path):
    """References to project scripts are not satisfied by a different checkout."""
    gaps = set()
    for skill in source.glob("research-*/SKILL.md"):
        text = skill.read_text(encoding="utf-8")
        for rel in re.findall(r"(?<![\w./-])scripts/[a-zA-Z0-9_-]+\.py\b", text):
            if not (project / rel).is_file() and not (skill.parent / rel).is_file():
                gaps.add(rel)
    return sorted(gaps)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skills-dir", type=Path, default=default_codex_skills_dir())
    parser.add_argument("--overwrite", action="store_true", help="Upgrade only known, unmodified older releases.")
    parser.add_argument("--research-only", action="store_true", help="Leave the entire drawing pair untouched.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true", help="Show the proposed transaction without writing.")
    modes.add_argument("--check", action="store_true", help="Verify the installed tree without writing.")
    parser.add_argument("--project", type=Path, help="Also check project scripts under the given project.")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parent
    target = args.skills_dir.expanduser().absolute()
    try:
        prepared = plan(root, target, args.overwrite, research_only=args.research_only)
        actions = prepared.actions
        for name, (status, _) in actions.items():
            print(f"{name}: {status}")
        gaps = project_gaps(root / "skills", args.project.expanduser()) if args.project else []
        if gaps:
            print("Missing project scripts: " + ", ".join(gaps), file=sys.stderr)
            print("Initialize the project with init_research_workflow.py --project <path>.", file=sys.stderr)
            return 1
        if any(status.startswith("blocked") for status, _ in actions.values()):
            return 2
        if args.check:
            return int(any(status != "identical" for status, _ in actions.values()))
        if not args.dry_run:
            apply(root, target, prepared)
    except (OSError, KeyError, ValueError) as exc:
        print(f"Installation stopped: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
