"""Read-only inventory of project tooling and installed research skills."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import re
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2]
PROJECT_COPY = {"scripts/recompute_prediction_metrics.py", "scripts/audit_freshness.py"}
# Probe distribution metadata without importing the user's project or scientific stack.
DISTRIBUTIONS = ("requests", "urllib3", "matplotlib", "numpy", "pandas", "python-pptx")


def inspect(skills: Path, project: Path) -> dict:
    required = {}
    standalone = set()
    entries = sorted(skills.glob("research-*/SKILL.md"))
    if not entries:
        raise ValueError("No research skill inventory found.")
    for entry in entries:
        for rel in re.findall(r"(?<![\w./-])scripts/[a-zA-Z0-9_-]+\.py\b", entry.read_text(encoding="utf-8")):
            if (entry.parent / rel).is_file():
                standalone.add(f"{entry.parent.name}/{rel}")
                if rel not in PROJECT_COPY:
                    continue
            required.setdefault(rel, set()).add(entry.parent.name)
    if not required:
        raise ValueError("No project script references found. Check the installed skill entries.")
    missing = sorted(rel for rel in required if not (project / rel).is_file())
    versions = {}
    for package in DISTRIBUTIONS:
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = None
    return {
        "skills_inspected": len(entries),
        "project_exists": project.is_dir(),
        "required_by": {key: sorted(names) for key, names in sorted(required.items())},
        "missing": missing,
        "standalone": sorted(standalone),
        "scripts_ready": not missing,
        "packages": versions,
        "missing_packages": sorted(key for key, version in versions.items() if not version),
        "next_step": "Initialize a new project with init_research_workflow.py or restore the missing project files."
        if missing
        else "Check the project requirements and run the task-specific smoke tests.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--require-runtime", action="store_true", help="Also fail on missing core package metadata.")
    args = parser.parse_args()
    try:
        report = inspect(SKILLS, args.project.expanduser())
    except (ValueError, OSError) as exc:
        print(json.dumps({"error": str(exc)}) if args.json else str(exc))
        return 2
    if args.json:
        print(json.dumps(report, sort_keys=True, indent=2))
    else:
        print(f"Project scripts required: {len(report['required_by'])}. Missing: {len(report['missing'])}.")
        for path in report["missing"]:
            print("Missing", path, *report["required_by"][path])
        for path in report["standalone"]:
            print("Bundled", path)
        for package, version in report["packages"].items():
            print(package, version or "not found")
        print(report["next_step"])
        print("Only paths and package metadata were checked. No project code was run.")
    return int(not report["scripts_ready"] or (args.require_runtime and bool(report["missing_packages"])))


if __name__ == "__main__":
    raise SystemExit(main())
