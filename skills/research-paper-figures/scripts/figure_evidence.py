"""Local-only evidence binding for the figure renderer. Never run a declared producer."""

from __future__ import annotations

import ast
import csv
import hashlib
import json
import math
import os
import re
from pathlib import Path
from typing import Any

FORMATS = {"svg", "pdf", "png", "eps", "jpg", "jpeg", "tif", "tiff"}
PANELS = {"multi_panel", "asymmetric_hero"}
CURVES = {"line_trend", "threshold_curve"}


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("duplicate JSON fields could overwrite evidence")
    return record


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_fields)


def data_digest(data: Any) -> str:
    """Stable identity for the values sent to the plotting template, including every panel."""
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def snapshot(path: Path, base: Path) -> dict[str, Any]:
    """Mirror the audit_freshness snapshot fields, allowing portable standalone skill use."""
    # macOS 的 /var 与 /private/var 可能指向同一个临时目录。先解析父目录，
    # 保留最后一层文件名，避免路径别名引起误报，并能发现链接目标变更。
    path = path.parent.resolve() / path.name
    base = base.resolve()
    relative = path if path.drive != base.drive else Path(os.path.relpath(path, base))
    record = {"path": relative.as_posix(), "state": "missing", "sha256": None, "size_bytes": None}
    try:
        if not path.is_file():
            if path.exists():
                record["state"] = "not_a_file"
            return record
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
                size += len(chunk)
        record.update(state="present" if size else "empty", sha256=digest.hexdigest(), size_bytes=size)
    except OSError:
        record["state"] = "unreadable"
    return record


def _check_digest(role: str, declared: Any, actual: str | None, issues: list[str]) -> None:
    if not isinstance(declared, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", declared):
        issues.append(f"{role} requires a 64-character hexadecimal SHA-256")
    elif declared.lower() != actual:
        issues.append(f"{role} SHA-256 mismatch")


def _check_producer(path: Path) -> str:
    """Inspect structure and Python syntax without importing the file or running notebook cells."""
    if path.suffix.lower() == ".py":
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=path.name)
        if any(
            not isinstance(stmt, ast.Pass) and not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant))
            for stmt in tree.body
        ):
            return "python_syntax_checked"
    elif path.suffix.lower() == ".ipynb":
        notebook = load_json(path)
        if not isinstance(notebook, dict) or not isinstance(notebook.get("cells"), list):
            raise ValueError("invalid notebook structure")
        for cell in notebook["cells"]:
            if isinstance(cell, dict) and cell.get("cell_type") == "code":
                source = cell.get("source", "")
                if isinstance(source, list):
                    source = "".join(source)
                if isinstance(source, str) and any(
                    line.strip() and not line.lstrip().startswith("#") for line in source.splitlines()
                ):
                    return "notebook_code_present"
    else:
        raise ValueError("unsupported producer format, use .py or .ipynb")
    raise ValueError("producer contains no reviewable code")


def _check_table(path: Path) -> None:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter="\t" if path.suffix.lower() == ".tsv" else ",", strict=True)
        fields = next(reader, [])
        if not fields or not all(s.strip() for s in fields) or len(set(fields)) != len(fields):
            raise ValueError("invalid or duplicate table columns")
        count = 0
        for row in reader:
            if len(row) != len(fields) or not any(s.strip() for s in row):
                raise ValueError("invalid table row")
            count += 1
        if not count:
            raise ValueError("table contains no rows")


def _check_values(data: dict[str, Any], issues: list[str]) -> None:
    """Some plotting functions silently discard nonfinite values or empty groups."""

    def finite(value: Any) -> bool:
        if isinstance(value, list):
            return bool(value) and all(finite(item) for item in value)
        try:
            return not isinstance(value, bool) and math.isfinite(float(value))
        except (ValueError, TypeError, OverflowError):
            return False

    for key in ("x", "y", "values", "errors", "matrix", "estimates", "ci_low", "ci_high", "lower", "upper"):
        if key in data and not finite(data[key]):
            issues.append(f"expected nonempty finite numbers in {key}")
    for key in ("series", "groups"):
        if key in data:
            items = data[key]
            if (
                not isinstance(items, list)
                or not items
                or not all(isinstance(s, dict) and "values" in s for s in items)
            ):
                issues.append(f"{key} needs at least one complete series")
            else:
                for item in items:
                    _check_values(item, issues)


def _vector(values: Any, length: int | None = None) -> bool:
    return (
        isinstance(values, list)
        and bool(values)
        and (length is None or len(values) == length)
        and all(not isinstance(value, (list, dict)) for value in values)
    )


def _check_dimensions(template: str, data: dict[str, Any], issues: list[str], prefix: str = "") -> None:
    """Check lengths before sorting, zipping or broadcasting can hide a missing observation."""
    # 哈希相同只能证明输入没有变化。先检查每组数据和坐标的对应关系，
    # 避免排序截断森林图的尾行，或把一个柱高自动复制到多个类别。
    series = data.get("series")
    if template in CURVES | {"grouped_bar", "radar"}:
        if not isinstance(series, list) or not series:
            issues.append(f"{prefix}{template} requires a nonempty series list")
            return
    elif "series" in data:
        issues.append(f"{prefix}{template} would ignore data.series")
    if "groups" in data and template != "distribution":
        issues.append(f"{prefix}{template} would ignore data.groups")
    if "errors" in data and template not in {"log_bar", "ablation_barh"}:
        issues.append(f"{prefix}{template} would ignore top-level errors")

    if template in CURVES | {"scatter"}:
        axis = "x"
    elif template in {"grouped_bar", "log_bar"}:
        axis = "categories"
    elif template in {"forest", "radar", "ablation_barh"}:
        axis = "labels"
    else:
        return
    if not _vector(data.get(axis)):
        issues.append(f"{prefix}{template} needs a nonempty {axis} vector")
        return
    count = len(data[axis])

    def check_bars(item: dict[str, Any], where: str) -> None:
        if not _vector(item.get("values"), count):
            issues.append(f"{where} values must match {count} {axis}")
        # Matplotlib 接受一个公共误差、每柱一个对称误差，或上下各一行。
        errors = item.get("errors")
        if isinstance(errors, list) and not (
            _vector(errors, count) or (len(errors) == 2 and all(_vector(row, count) for row in errors))
        ):
            issues.append(f"{where} errors must match {count} {axis}")

    if template == "forest":
        for key in ("estimates", "ci_low", "ci_high"):
            if not _vector(data.get(key), count):
                issues.append(f"{prefix}forest {key} must match {count} labels")
    elif template in {"log_bar", "ablation_barh"}:
        check_bars(data, f"{prefix}{template}")
    elif template == "scatter":
        if not _vector(data.get("y"), count):
            issues.append(f"{prefix}scatter y must match {count} x coordinates")
    else:
        for number, item in enumerate(series, start=1):
            if not isinstance(item, dict):
                continue  # _check_values records malformed series separately.
            where = f"{prefix}{template} series {number}"
            if template == "grouped_bar":
                check_bars(item, where)
                continue
            if "errors" in item:
                issues.append(f"{where} would ignore explicit errors")
            if template in CURVES:
                name = item.get("name")
                if not isinstance(name, str) or not name.strip() or name.startswith("_"):
                    issues.append(f"{where} needs a visible legend name")
            values = item.get("values")
            # 折线允许多次重复实验。每行代表一次实验，每列对应同一个 x。
            if (
                template in CURVES
                and isinstance(values, list)
                and values
                and all(_vector(row, count) for row in values)
            ):
                continue
            if not _vector(values, count):
                issues.append(f"{where} values must match {count} {axis} entries per run")


def _check_layout(spec: dict[str, Any], issues: list[str]) -> None:
    if spec["template"] not in PANELS:
        _check_values(spec.get("data", {}), issues)
        _check_dimensions(spec["template"], spec.get("data", {}), issues)
        if spec.get("panels"):
            issues.append("standalone templates would ignore panels")
        return
    if any(key in spec.get("data", {}) for key in ("series", "groups")):
        issues.append("panel layouts would ignore top-level series or groups")
    asymmetric = spec["template"] == "asymmetric_hero" or spec.get("style", {}).get("layout") == "asymmetric"
    panels = spec.get("panels")
    if not isinstance(panels, list) or not 1 <= len(panels) <= (5 if asymmetric else 4):
        issues.append("panel count must fit the selected layout")
        return
    supported = {"grouped_bar", "line_trend", "scatter", "heatmap"}
    if asymmetric:
        supported.update({"log_bar", "ablation_barh", "threshold_curve", "confusion_heatmap", "distribution", "forest"})
    for number, panel in enumerate(panels, start=1):
        if (
            not isinstance(panel, dict)
            or panel.get("template") not in supported
            or not isinstance(panel.get("data"), dict)
            or not panel["data"]
        ):
            issues.append(f"panel {number} is empty or unsupported in this layout")
            continue
        _check_values(panel["data"], issues)
        _check_dimensions(panel["template"], panel["data"], issues, f"panel {number} ")
        series = panel["data"].get("series")
        if panel["template"] == "grouped_bar" and isinstance(series, list) and len(series) != 1:
            issues.append(f"panel {number} grouped_bar would drop series, use a standalone grouped_bar")


def collect(spec: dict[str, Any], spec_path: Path, renderer: Path, base: Path) -> dict[str, Any]:
    """Collect only this figure's dependencies. Source paths are relative to the spec."""
    if not isinstance(spec, dict) or not isinstance(spec.get("template"), str):
        raise ValueError("invalid figure specification")
    if not isinstance(spec.get("data", {}), dict) or not isinstance(spec.get("style", {}), dict):
        raise ValueError("data and style must be objects")
    audit = spec.get("audit", {})
    if not isinstance(audit, dict):
        raise ValueError("audit must be an object")
    issues: list[str] = []
    inputs: dict[str, Any] = {}
    for name in ("figure_id", "claim", "caption", "experiment_id", "metric_definition"):
        value = (audit if name in {"experiment_id", "metric_definition"} else spec).get(name)
        if not isinstance(value, str) or not value.strip() or value.lower().strip() in {"demo", "tbd", "todo"}:
            issues.append(f"missing or placeholder {name}")
    if not str(spec.get("figure_id", "")).startswith("FIG-"):
        issues.append("use a manuscript FIG-* identifier")
    _check_layout(spec, issues)
    key = "panels" if spec["template"] in PANELS else "data"
    payload = spec.get(key)
    if not payload:
        issues.append(f"empty plot {key}")
    plot_hash = data_digest(payload)
    if "plot_data_sha256" in audit:
        _check_digest("plot_data", audit["plot_data_sha256"], plot_hash, issues)

    def record(role: str, path: Path, digest_key: str | None = None) -> bool:
        item = snapshot(path, base)
        inputs[role] = item
        if item["state"] != "present":
            issues.append(f"{role} is {item['state']}")
            return False
        if digest_key and digest_key in audit:
            _check_digest(role, audit[digest_key], item["sha256"], issues)
        return True

    record("spec", spec_path)
    record("renderer", renderer)
    record("evidence_checker", Path(__file__))
    if spec["template"] == "image_plate":
        data = spec.get("data", {})
        style = spec.get("style", {})
        paths = data.get("paths", [])
        rows, cols = int(data.get("rows", 2)), int(data.get("cols", 3))
        if not isinstance(paths, list) or min(rows, cols) < 1 or len(paths) != rows * cols:
            issues.append("image_plate needs exactly one local source per slot, no synthetic placeholders")
        else:
            for index, name in enumerate(paths):
                if isinstance(name, str) and name.strip() and "://" not in name:
                    record(f"image_{index}", spec_path.parent / name)
                else:
                    issues.append(f"image_plate source {index} requires a local path")
        if style.get("scale_bar", True) and str(style.get("scale_label", "")).strip().lower() in {"", "demo"}:
            issues.append("image_plate requires a reviewed scale label or scale_bar=false")
    producer = audit.get("script_or_notebook")
    producer_review = "unavailable"
    if not isinstance(producer, str) or not producer.strip() or "://" in producer:
        issues.append("script_or_notebook needs a local file")
    else:
        script_path = spec_path.parent / producer
        if record("script_or_notebook", script_path, "script_sha256"):
            try:
                producer_review = _check_producer(script_path)
            except (OSError, ValueError, SyntaxError, TypeError) as exc:
                issues.append(f"script_or_notebook: {exc}")

    # 受限数据编号和远程地址只用于定位。核对本地授权切片时，不联机取数，
    # 不把凭据写入清单，也不据此宣称已核验不可访问的原始数据库。
    kind = audit.get("source_kind", "file")
    source = audit.get("source_data") or (spec.get("data") or {}).get("source")
    binding = "unavailable"
    if not isinstance(source, str) or not source.strip() or source.strip().lower().startswith("demo"):
        issues.append("source_data is missing or demo data")
    elif kind == "inline":
        _check_digest("inline source_data", audit.get("source_data_sha256"), plot_hash, issues)
        binding = "inline_digest"
    elif kind in {"file", "restricted", "remote"}:
        local = source if kind == "file" else audit.get("source_snapshot")
        if not isinstance(local, str) or not local.strip() or "://" in local:
            issues.append("source_data requires a local file or an authorized source_snapshot")
        else:
            source_path = spec_path.parent / local
            if record("source_data", source_path, "source_data_sha256"):
                if kind != "file" and "source_data_sha256" not in audit:
                    issues.append("pin the approved source_snapshot with source_data_sha256")
                if source_path.resolve() == spec_path.resolve():
                    issues.append("use source_kind=inline for values stored in the spec itself")
                try:
                    if source_path.suffix.lower() == ".json":
                        frozen = load_json(source_path)
                        if isinstance(frozen, dict) and key in frozen:
                            frozen = frozen[key]
                        if data_digest(frozen) != plot_hash:
                            issues.append(f"frozen JSON {key} differs from the plotted values")
                        else:
                            binding = "json_equal"
                    elif source_path.suffix.lower() in {".csv", ".tsv"}:
                        _check_table(source_path)
                        for field in ("source_data_sha256", "plot_data_sha256", "script_sha256"):
                            if field not in audit:
                                issues.append(f"derived table requires a reviewed {field}")
                        binding = "derived_digests"
                    else:
                        issues.append("unsupported source format, use JSON, CSV or TSV")
                except (OSError, TypeError, ValueError, csv.Error) as exc:
                    issues.append(f"source_data: {exc}")
    else:
        issues.append("unsupported source_kind")
    upstream = audit.get("upstream_files", [])
    if not isinstance(upstream, list) or not all(
        isinstance(item, str) and item.strip() and "://" not in item for item in upstream
    ):
        issues.append("upstream_files must be an array of local paths")
    else:
        for number, name in enumerate(upstream):
            record(f"upstream_{number}", spec_path.parent / name)
    return {
        "schema_version": 1,
        "figure_id": spec.get("figure_id"),
        "source_kind": kind,
        "binding": binding,
        "plot_data_sha256": plot_hash,
        "producer_review": producer_review,
        "producer_executed": False,
        "inputs": inputs,
        "issues": issues,
    }


def check_evidence(manifest: Path, renderer: Path) -> None:
    """Rebuild this figure's input list from its spec so even a missing dependency row fails closed."""
    saved = load_json(manifest)
    if not isinstance(saved, dict) or saved.get("mode") != "final" or saved.get("issues") != []:
        raise ValueError("expected a clean final evidence manifest")
    base = manifest.parent
    spec_path = base / saved["inputs"]["spec"]["path"]
    try:
        current = collect(load_json(spec_path), spec_path, renderer, base)
    except (OSError, ValueError) as exc:
        raise ValueError(f"STALE: cannot review figure spec: {exc}") from exc
    if current["issues"]:
        raise ValueError("STALE: " + ", ".join(current["issues"]))
    if current != {k: v for k, v in saved.items() if k not in {"outputs", "formats", "mode"}}:
        changed = [role for role, row in current["inputs"].items() if saved["inputs"].get(role) != row]
        raise ValueError("STALE: changed inputs or evidence: " + ", ".join(changed))
    formats, outputs = saved.get("formats"), saved.get("outputs")
    if not isinstance(formats, list) or not formats or not set(formats) <= FORMATS:
        raise ValueError("invalid export list")
    if not isinstance(outputs, dict) or set(outputs) != set(formats) | {"qa.md"}:
        raise ValueError("missing final exports or QA report")
    stem = manifest.name.removesuffix(".evidence.json")
    for fmt, entry in outputs.items():
        if (
            not isinstance(entry, dict)
            or entry.get("state") != "present"
            or snapshot(base / f"{stem}.{fmt}", base) != entry
        ):
            raise ValueError(f"STALE: output {fmt} changed or disappeared")
