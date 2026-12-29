#!/usr/bin/env python3
"""Record and check whether an explicit audit input set has changed."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STORE_RELATIVE = Path("docs/thesis/audit-freshness.json")
AUDIT_KEY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
VALID_TIERS = {"quick", "advisor", "final"}
VALID_RESULTS = {"pass", "pass_with_notes", "issues_found", "no_go"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inside_root(root: Path, relative: str) -> Path:
    if Path(relative).is_absolute():
        raise ValueError(f"Audit input must be project-relative: {relative}")
    path = (root / relative).resolve()
    try:
        path.relative_to(root)
    except ValueError as error:
        raise ValueError(f"Audit input resolves outside the project root: {relative}") from error
    return path


def load_store(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"schema_version": 1, "audits": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("audits"), list):
        raise ValueError(f"Unsupported audit freshness record: {path}")
    # 空清单无法证明复核过任何输入。旧记录被截断或条目格式损坏时也必须停止。
    for entry in data["audits"]:
        if not isinstance(entry, dict) or not all(
            isinstance(entry.get(key), str) and entry[key] for key in ("audit_key", "audit_id", "tier", "result")
        ):
            raise ValueError("Incomplete audit identity")
        if entry["tier"] not in VALID_TIERS or entry["result"] not in VALID_RESULTS:
            raise ValueError("Invalid audit status")
        inputs = entry.get("inputs")
        if not isinstance(inputs, list) or not inputs:
            raise ValueError("Empty audit inputs")
        for item in inputs:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"]:
                raise ValueError("Missing audit input path")
            if item.get("state") == "present":
                if not re.fullmatch(r"[0-9a-f]{64}", str(item.get("sha256", ""))):
                    raise ValueError("Invalid audit SHA-256")
            elif item.get("state") not in {"missing", "not_a_file"} or entry["result"] in {"pass", "pass_with_notes"}:
                raise ValueError("Invalid input state for recorded audit")
    return data


def write_store(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def snapshot_input(root: Path, relative: str) -> dict[str, Any]:
    path = inside_root(root, relative)
    if path == inside_root(root, STORE_RELATIVE.as_posix()):
        raise ValueError('The audit log cannot serve as its own input')
    item: dict[str, Any] = {"path": Path(relative).as_posix()}
    if not path.exists():
        item.update({"state": "missing", "sha256": None, "size_bytes": None})
    elif not path.is_file():
        item.update({"state": "not_a_file", "sha256": None, "size_bytes": None})
    else:
        item.update({"state": "present", "sha256": sha256_file(path), "size_bytes": path.stat().st_size})
    return item


def record_audit(root: Path, args: argparse.Namespace) -> int:
    if not AUDIT_KEY_RE.fullmatch(args.audit_key):
        raise ValueError("audit-key may contain letters, digits, dot, underscore, and hyphen only")
    if args.tier not in VALID_TIERS or args.result not in VALID_RESULTS:
        raise ValueError("Unknown audit tier or result")
    if not args.files:
        raise ValueError("Record at least one file with --files")
    inputs = [snapshot_input(root, relative) for relative in dict.fromkeys(args.files)]
    if args.result in {"pass", "pass_with_notes"} and any(item["state"] != "present" for item in inputs):
        raise ValueError("A passing audit snapshot may include only existing regular files; use issues_found/no_go for missing inputs")
    now = datetime.now(timezone.utc)
    audit_id = f"{args.audit_key}-{now.strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
    entry = {
        "audit_id": audit_id,
        "audit_key": args.audit_key,
        "tier": args.tier,
        "result": args.result,
        "recorded_at": now.isoformat(timespec="seconds"),
        "inputs": inputs,
        "notes": args.notes or "",
    }
    store_path = inside_root(root, STORE_RELATIVE.as_posix())
    store = load_store(store_path)
    store["audits"].append(entry)
    write_store(store_path, store)
    print(f"Recorded {audit_id}: {args.tier}/{args.result}, {len(inputs)} input(s)")
    missing = [item["path"] for item in inputs if item["state"] != "present"]
    if missing:
        print("Inputs absent or not regular files at audit time: " + ", ".join(missing))
    print(f"Record: {STORE_RELATIVE.as_posix()}")
    return 0


def check_audit(root: Path, args: argparse.Namespace) -> int:
    if not AUDIT_KEY_RE.fullmatch(args.audit_key):
        raise ValueError("audit-key may contain letters, digits, dot, underscore, and hyphen only")
    store_path = inside_root(root, STORE_RELATIVE.as_posix())
    store = load_store(store_path)
    matches = [
        entry for entry in store["audits"]
        if entry.get("audit_key") == args.audit_key and (args.tier is None or entry.get("tier") == args.tier)
    ]
    if not matches:
        print(f"No freshness record found for {args.audit_key}.")
        return 1
    entry = matches[-1]
    changed: list[str] = []
    unchanged = 0
    for previous in entry.get("inputs", []):
        current = snapshot_input(root, previous["path"])
        if current["state"] != previous.get("state") or current.get("sha256") != previous.get("sha256"):
            changed.append(previous["path"])
        else:
            unchanged += 1
    print(f"Audit: {entry['audit_id']} ({entry['tier']}/{entry['result']})")
    if changed:
        print("STALE: audited inputs changed or disappeared: " + ", ".join(changed))
        print("Rerun the affected checks before relying on this audit result.")
        return 1
    print(f"FRESH: all {unchanged} recorded input(s) match their audit-time hashes.")
    if entry["result"] not in {"pass", "pass_with_notes"}:
        print(f"The audit itself is not a pass ({entry['result']}); freshness does not close its findings.")
        return 2
    print("The recorded audit result remains applicable to these unchanged inputs.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Track audit freshness by explicit project-file hashes.")
    parser.add_argument("--project", default=".", help="Project root; defaults to the current directory.")
    subparsers = parser.add_subparsers(dest="action", required=True)
    record_parser = subparsers.add_parser("record", help="Append an audit snapshot after completing an audit.")
    record_parser.add_argument("--audit-key", required=True, help="Stable key, e.g. thesis-advisor or claims-CLM-102.")
    record_parser.add_argument("--tier", required=True, choices=sorted(VALID_TIERS))
    record_parser.add_argument("--result", required=True, choices=sorted(VALID_RESULTS))
    record_parser.add_argument("--files", nargs="+", required=True, help="Files audited, relative to --project.")
    record_parser.add_argument("--notes", help="Optional concise scope or version note.")
    check_parser = subparsers.add_parser("check", help="Compare current hashes with the latest recorded audit.")
    check_parser.add_argument("--audit-key", required=True)
    check_parser.add_argument("--tier", choices=sorted(VALID_TIERS), help="Optional tier filter.")
    args = parser.parse_args()
    root = Path(args.project).resolve()
    try:
        status = record_audit(root, args) if args.action == "record" else check_audit(root, args)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    raise SystemExit(status)


if __name__ == "__main__":
    main()
