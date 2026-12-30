#!/usr/bin/env python3
"""Record and check whether an explicit audit input set has changed."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
import time
import uuid
from contextlib import contextmanager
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


@contextmanager
def exclusive_append(path: Path, timeout: float = 10.0):
    """保护加载、追加、替换整段操作。仅保证单次替换的原子性仍会丢掉并发提交。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    token = path.with_name(path.name + ".lock")
    deadline = time.monotonic() + timeout
    while True:
        try:
            owner = token.open("x", encoding="utf-8")
            break
        except FileExistsError as exc:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Audit writer still active or interrupted. Inspect {token} before retrying.") from exc
            time.sleep(0.03)
    try:
        with owner:
            owner.write(datetime.now(timezone.utc).isoformat())
        yield
    finally:
        token.unlink(missing_ok=True)


def snapshot_input(root: Path, relative: str) -> dict[str, Any]:
    path = inside_root(root, relative)
    store_path = inside_root(root, STORE_RELATIVE.as_posix())
    if path in (store_path, store_path.with_name(store_path.name + ".lock")):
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
    with exclusive_append(store_path):
        store = load_store(store_path)
        store["audits"].append(entry)
        write_store(store_path, store)
    print(f"Recorded {audit_id}: {args.tier}/{args.result}, {len(inputs)} input(s)")
    missing = [item["path"] for item in inputs if item["state"] != "present"]
    if missing:
        print("Inputs absent or not regular files at audit time: " + ", ".join(missing))
    print(f"Record: {STORE_RELATIVE.as_posix()}")
    return 0


def compare_entry(root: Path, entry: dict, cache: dict) -> dict:
    """共享文件只读一次。复核结论和文件是否变化是两个独立维度。"""
    changed = []
    for previous in entry["inputs"]:
        rel = previous["path"]
        if rel not in cache:
            cache[rel] = snapshot_input(root, rel)
        current = cache[rel]
        if current["state"] != previous["state"] or current["sha256"] != previous.get("sha256"):
            changed.append(rel)
    return {
        "audit_key": entry["audit_key"],
        "audit_id": entry["audit_id"],
        "tier": entry["tier"],
        "result": entry["result"],
        "changed": changed,
        "reusable": not changed and entry["result"] in {"pass", "pass_with_notes"},
    }


def affected_audits(root: Path, args: argparse.Namespace) -> int:
    store = load_store(inside_root(root, STORE_RELATIVE.as_posix()))
    latest = {}
    for entry in store["audits"]:
        if args.tier is None or entry["tier"] == args.tier:
            latest[entry["audit_key"], entry["tier"]] = entry
    cache = {}
    rows = [compare_entry(root, latest[key], cache) for key in sorted(latest)]
    if args.json:
        print(json.dumps({"audits": rows, "unique_paths_checked": len(cache)}, ensure_ascii=True, indent=2))
    else:
        if not rows:
            print("No matching audits recorded.")
        for row in rows:
            status = "STALE" if row["changed"] else ("FRESH" if row["reusable"] else "UNRESOLVED")
            print(status, row["tier"], row["audit_key"], row["result"], *row["changed"])
    if not rows or any(row["changed"] for row in rows):
        return 1
    return 0 if all(row["reusable"] for row in rows) else 2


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
    changed = compare_entry(root, entry, {})["changed"]
    unchanged = len(entry["inputs"]) - len(changed)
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
    affected = subparsers.add_parser("affected", help="Recheck the latest snapshot per audit key and tier.")
    affected.add_argument("--tier", choices=sorted(VALID_TIERS))
    affected.add_argument("--json", action="store_true", help="Emit per-audit results and changed input paths.")
    args = parser.parse_args()
    root = Path(args.project).resolve()
    try:
        actions = {"record": record_audit, "check": check_audit, "affected": affected_audits}
        status = actions[args.action](root, args)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    raise SystemExit(status)


if __name__ == "__main__":
    main()
