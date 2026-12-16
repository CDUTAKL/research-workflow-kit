#!/usr/bin/env python3
"""Build a small, path-and-hash evidence index for one CLM without copying data."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_HASH_BYTES = 10 * 1024 * 1024
MAX_ARTIFACTS = 300
ID_PATTERNS = {
    "SEC": re.compile(r"\bSEC-[A-Z0-9]+(?:-[A-Z0-9]+)*\b", re.IGNORECASE),
    "SEG": re.compile(r"\bSEG-[A-Z0-9]+(?:-[A-Z0-9]+)*\b", re.IGNORECASE),
    "EXP": re.compile(r"\bEXP-(?:AUTO-)?\d+\b", re.IGNORECASE),
    "DATA": re.compile(r"\bDATA-\d+\b", re.IGNORECASE),
    "FIG": re.compile(r"\bFIG-[A-Z0-9]+(?:-[A-Z0-9]+)*\b", re.IGNORECASE),
    "CIT": re.compile(r"\bCIT-\d+\b", re.IGNORECASE),
    "BMK": re.compile(r"\bBMK-\d+\b", re.IGNORECASE),
    "MAT": re.compile(r"\bMAT-[A-Z0-9]+(?:-[A-Z0-9]+)*\b", re.IGNORECASE),
}
PATH_PATTERN = re.compile(r"(?<![A-Za-z0-9._-])(?:outputs|scripts|src|configs|data|docs|figures)/[A-Za-z0-9_.@+-]+(?:/[A-Za-z0-9_.@+-]+)*(?![A-Za-z0-9._-])")
MANIFEST_FILES = (
    "manifest.json",
    "metrics.json",
    "config_resolved.json",
    "environment.txt",
    "environment-snapshot.json",
    "checksums.sha256",
    "summary.md",
)


def parse_table(section_text: str) -> tuple[list[str], list[dict[str, str]]]:
    lines = section_text.splitlines()
    table_lines = [line for line in lines if line.strip().startswith("|")]
    if len(table_lines) < 2:
        return [], []
    headers = [cell.strip().strip("`") for cell in table_lines[0].strip().strip("|").split("|")]
    rows: list[dict[str, str]] = []
    for line in table_lines[1:]:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in cells):
            continue
        if len(cells) < len(headers):
            cells.extend([""] * (len(headers) - len(cells)))
        rows.append(dict(zip(headers, cells)))
    return headers, rows


def section_text(text: str, title: str) -> str:
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if re.fullmatch(r"#{2,3}\s+" + re.escape(title) + r"\s*", line)), None)
    if start is None:
        return ""
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"#{1,3}\s+", lines[i])), len(lines))
    return "\n".join(lines[start + 1 : end])


def table_from_file(path: Path, title: str) -> tuple[list[str], list[dict[str, str]]]:
    if not path.exists():
        return [], []
    return parse_table(section_text(path.read_text(encoding="utf-8-sig"), title))


def ids_in(text: str, kind: str) -> set[str]:
    return {match.upper() for match in ID_PATTERNS[kind].findall(text)}


def safe_project_path(root: Path, relative: str) -> Path | None:
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sanitize_record(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: sanitize_record(item) for key, item in value.items()}
    if isinstance(value, list):
        return [sanitize_record(item) for item in value]
    if isinstance(value, str):
        value = re.sub(r"(?<![A-Za-z0-9])(/Users/)[^/\s`]+", "~/", value)
        return re.sub(r"(?i)([A-Z]:\\Users\\)[^\\\s`]+", r"%USERPROFILE%\\", value)
    return value


def indexed_rows(path: Path, section: str) -> list[tuple[int, dict[str, str]]]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8-sig")
    body = section_text(text, section)
    _, rows = parse_table(body)
    body_lines = body.splitlines()
    result: list[tuple[int, dict[str, str]]] = []
    table_seen = False
    header_seen = False
    for line_number, line in enumerate(body_lines, start=1):
        if not line.strip().startswith("|"):
            continue
        if not table_seen:
            table_seen = True
            header_seen = True
            continue
        if header_seen and re.fullmatch(r"\|[\s:|-]+\|", line.strip()):
            continue
        if rows:
            row_index = len(result)
            if row_index < len(rows):
                result.append((line_number, rows[row_index]))
    return result


def collect_bundle(root: Path, claim_id: str, extra_files: list[str]) -> dict[str, Any]:
    thesis = root / "docs" / "thesis"
    claim_path = thesis / "claim-evidence-map.md"
    claim_headers, claim_rows = table_from_file(claim_path, "Claim Table")
    if not claim_headers or "Claim ID" not in claim_headers:
        raise ValueError("Claim Table or Claim ID column is missing from docs/thesis/claim-evidence-map.md")
    matches = [row for row in claim_rows if row.get("Claim ID", "").strip(" `") == claim_id]
    if len(matches) != 1:
        raise ValueError(f"Expected one active claim row for {claim_id}; found {len(matches)}")
    claim = matches[0]

    related_text = [" | ".join(claim.values())]
    relation_sources = [
        (claim_path, "Result-To-Claim Review"),
        (claim_path, "Data Support Checks"),
        (claim_path, "Section Citation Links"),
        (thesis / "data-availability.md", "Result Data Traceability"),
        (thesis / "benchmark-report-schema.md", "Benchmark Registry"),
        (thesis / "material-passport.md", "Material Registry"),
        (thesis / "material-passport.md", "Claim Handoff"),
    ]
    for path, section in relation_sources:
        for _, row in indexed_rows(path, section):
            row_text = " | ".join(row.values())
            if re.search(rf"\b{re.escape(claim_id)}\b", row_text):
                related_text.append(row_text)

    linked = {kind: set() for kind in ID_PATTERNS}
    for text in related_text:
        for kind in linked:
            linked[kind].update(ids_in(text, kind))

    benchmark_path = thesis / "benchmark-report-schema.md"
    _, benchmark_rows = table_from_file(benchmark_path, "Benchmark Registry")
    selected_benchmarks = [
        row for row in benchmark_rows
        if re.search(rf"\b{re.escape(claim_id)}\b", row.get("Claim ID", ""))
        or row.get("Benchmark ID", "").strip(" `").upper() in linked["BMK"]
    ]
    for row in selected_benchmarks:
        for kind in linked:
            linked[kind].update(ids_in(" | ".join(row.values()), kind))

    registry_path = thesis / "experiment-registry.md"
    _, experiment_rows = table_from_file(registry_path, "Experiment Table")
    selected_experiments: list[dict[str, str]] = []
    selected_exp_roots = linked["EXP"]
    for row in experiment_rows:
        exp_id = row.get("Experiment ID", "").strip(" `")
        exp_root = next(iter(ids_in(exp_id, "EXP")), "")
        if exp_root and any(exp_root == ref or exp_root.startswith(ref + "-") for ref in selected_exp_roots):
            selected_experiments.append(row)
            for kind in linked:
                linked[kind].update(ids_in(" | ".join(row.values()), kind))

    # Figure rows are selected by claim or linked experiment, keeping the packet focused.
    figure_path = thesis / "figure-plan.md"
    figure_records: list[dict[str, str]] = []
    _, figure_rows = table_from_file(figure_path, "Figure And Table List")
    for row in figure_rows:
        row_text = " | ".join(row.values())
        row_ids = ids_in(row_text, "FIG")
        has_claim = bool(re.search(rf"\b{re.escape(claim_id)}\b", row_text))
        has_experiment = bool(ids_in(row_text, "EXP") & linked["EXP"])
        if has_claim or has_experiment or row_ids & linked["FIG"]:
            figure_records.append(row)
            linked["FIG"].update(row_ids)

    citation_path = thesis / "citation-provenance.md"
    _, citation_rows = table_from_file(citation_path, "Citation Verification Registry")
    selected_citations = [row for row in citation_rows if row.get("Citation ID", "").strip(" `").upper() in linked["CIT"]]

    dataset_path = thesis / "data-availability.md"
    _, dataset_rows = table_from_file(dataset_path, "Dataset Registry")
    selected_datasets = [row for row in dataset_rows if row.get("Dataset ID", "").strip(" `").upper() in linked["DATA"]]
    _, trace_rows = table_from_file(dataset_path, "Result Data Traceability")
    selected_traces = [row for row in trace_rows if row.get("Claim ID", "").strip(" `") == claim_id]

    material_path = thesis / "material-passport.md"
    _, material_rows = table_from_file(material_path, "Material Registry")
    selected_materials = [row for row in material_rows if row.get("Material ID", "").strip(" `").upper() in linked["MAT"]]
    found_records = {
        "EXP": {next(iter(ids_in(row.get("Experiment ID", ""), "EXP")), "") for row in selected_experiments},
        "DATA": {row.get("Dataset ID", "").strip(" `").upper() for row in selected_datasets},
        "FIG": set().union(*(ids_in(" | ".join(row.values()), "FIG") for row in figure_records)) if figure_records else set(),
        "CIT": {row.get("Citation ID", "").strip(" `").upper() for row in selected_citations},
        "BMK": {row.get("Benchmark ID", "").strip(" `").upper() for row in selected_benchmarks},
        "MAT": {row.get("Material ID", "").strip(" `").upper() for row in selected_materials},
    }
    unresolved_ids = {
        kind: sorted(
            identifier for identifier in linked[kind]
            if not any(found == identifier or found.startswith(identifier + "-") for found in found_records[kind])
        )
        for kind in found_records
    }

    source_records: list[dict[str, Any]] = []
    source_records.append({"source": "docs/thesis/claim-evidence-map.md#Claim Table", "fields": claim})
    for source, rows in (
        ("docs/thesis/experiment-registry.md#Experiment Table", selected_experiments),
        ("docs/thesis/data-availability.md#Dataset Registry", selected_datasets),
        ("docs/thesis/data-availability.md#Result Data Traceability", selected_traces),
        ("docs/thesis/figure-plan.md#Figure And Table List", figure_records),
        ("docs/thesis/citation-provenance.md#Citation Verification Registry", selected_citations),
        ("docs/thesis/benchmark-report-schema.md#Benchmark Registry", selected_benchmarks),
        ("docs/thesis/material-passport.md#Material Registry", selected_materials),
    ):
        for row in rows:
            source_records.append({"source": source, "fields": row})

    referenced_text = "\n".join(related_text + [" | ".join(row.values()) for row in source_records if "fields" in row])
    candidate_paths = set(PATH_PATTERN.findall(referenced_text))
    candidate_paths.update(extra_files)
    artifacts: list[dict[str, Any]] = []
    hashed_files: list[tuple[str, str]] = []

    def inspect_artifact(relative: str) -> None:
        if len(artifacts) >= MAX_ARTIFACTS or any(item["path"] == relative for item in artifacts):
            return
        path = safe_project_path(root, relative)
        if path is None:
            artifacts.append({"path": relative, "status": "outside_project_not_read"})
            return
        if not path.exists():
            artifacts.append({"path": relative, "status": "missing"})
            return
        if path.is_dir():
            artifacts.append({"path": relative, "status": "directory_reference_only"})
            for name in MANIFEST_FILES:
                child = path / name
                if child.is_file():
                    inspect_artifact(child.relative_to(root).as_posix())
            return
        size = path.stat().st_size
        if size > MAX_HASH_BYTES:
            artifacts.append({"path": relative, "status": "too_large_not_hashed", "size_bytes": size})
            return
        digest = sha256_file(path)
        artifacts.append({"path": relative, "status": "hashed", "size_bytes": size, "sha256": digest})
        hashed_files.append((digest, relative))

    for item in sorted(candidate_paths):
        inspect_artifact(item.rstrip(".,;:)]}"))

    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "claim_id": claim_id,
        "claim": sanitize_record(claim),
        "linked_ids": {kind: sorted(values) for kind, values in linked.items()},
        "unresolved_ids": unresolved_ids,
        "experiments": sanitize_record(selected_experiments),
        "datasets": sanitize_record(selected_datasets),
        "data_traceability": sanitize_record(selected_traces),
        "figures_and_tables": sanitize_record(figure_records),
        "citations": sanitize_record(selected_citations),
        "benchmarks": sanitize_record(selected_benchmarks),
        "materials": sanitize_record(selected_materials),
        "source_records": sanitize_record(source_records),
        "artifacts": artifacts,
        "checksums": [{"sha256": digest, "path": relative} for digest, relative in hashed_files],
        "limitations": [
            "This is an index, not a copy of source data, model weights, or remote run folders.",
            "Large files and directories are not recursively copied or hashed; use their recorded manifests/checksums and remote URIs.",
            "A present path or checksum does not by itself validate scientific correctness or claim promotion.",
        ],
    }


def write_bundle(output_dir: Path, bundle: dict[str, Any]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    checksum_lines = [f"{item['sha256']}  {item['path']}" for item in bundle["checksums"]]
    (output_dir / "checksums.sha256").write_text("\n".join(checksum_lines) + ("\n" if checksum_lines else ""), encoding="utf-8")
    claim = bundle["claim"]
    lines = [
        f"# {bundle['claim_id']} 轻量证据包索引",
        "",
        f"- 生成时间（UTC）：{bundle['generated_at']}",
        f"- 主张状态：{claim.get('Status', '未记录')}",
        f"- 主张：{claim.get('Claim Draft', '未记录')}",
        f"- 关联 ID：{', '.join(value for values in bundle['linked_ids'].values() for value in values) or '未解析到'}",
        "",
        "## 证据记录",
    ]
    for item in bundle["source_records"]:
        fields = item.get("fields", {})
        label = fields.get("Experiment ID") or fields.get("Dataset ID") or fields.get("DATA ID") or fields.get("ID") or fields.get("Citation ID") or fields.get("Claim ID") or item["source"]
        lines.append(f"- `{label}`：`{item['source']}`")
    lines.extend(["", "## 本地文件索引", ""])
    if bundle["artifacts"]:
        lines.extend(f"- `{item['path']}`：{item['status']}" for item in bundle["artifacts"])
    else:
        lines.append("未从关联记录中解析到项目内文件路径。")
    unresolved = [f"{kind}: {', '.join(values)}" for kind, values in bundle["unresolved_ids"].items() if values]
    lines.extend(["", "## 尚未匹配到登记行", ""])
    if unresolved:
        lines.extend(f"- {value}" for value in unresolved)
    else:
        lines.append("所有已解析的 EXP/DATA/FIG/CIT/BMK/MAT ID 均找到对应登记行。")
    lines.extend(["", "## 使用边界", "", *[f"- {item}" for item in bundle["limitations"]], ""])
    (output_dir / "bundle.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a lightweight evidence index and checksums for one CLM.")
    parser.add_argument("--claim-id", required=True, help="Claim ID from the Claim Table, for example CLM-102.")
    parser.add_argument("--project", default=".", help="Project root containing docs/thesis/.")
    parser.add_argument("--output", help="Output directory, relative to project root. Defaults to outputs/claim-evidence-bundles/<CLM>.")
    parser.add_argument("--include", action="append", default=[], help="Additional project-relative file or directory to index; repeat as needed.")
    args = parser.parse_args()

    claim_id = args.claim_id.upper()
    if not re.fullmatch(r"CLM-\d+", claim_id):
        parser.error("--claim-id must use the CLM-<number> format")
    root = Path(args.project).resolve()
    output_relative = args.output or f"outputs/claim-evidence-bundles/{claim_id}"
    output_dir = safe_project_path(root, output_relative)
    if output_dir is None:
        parser.error("--output must remain inside the project root")
    try:
        bundle = collect_bundle(root, claim_id, args.include)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    write_bundle(output_dir, bundle)
    print(f"Evidence index written: {output_dir}")
    print(f"Source records: {len(bundle['source_records'])}; local artifact references: {len(bundle['artifacts'])}; hashed files: {len(bundle['checksums'])}")


if __name__ == "__main__":
    main()
