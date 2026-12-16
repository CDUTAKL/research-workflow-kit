"""Run cached, page-differential checks on a DOCX/PDF delivery pair.

This helper does not export PDFs or grant release approval. Export once with
Word/WPS after a meaningful edit batch, then use this command for fast checks.
The existing Stage 11/12 academic, institutional, and full-page visual gates
remain authoritative for final delivery.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

SCHEMA_VERSION = 1
POPPLER_TOOLS = ("pdfinfo", "pdftotext", "pdfimages", "pdftoppm")
REQUIRED_DOCX_PARTS = ("[Content_Types].xml", "word/document.xml")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def run_command(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, check=False, timeout=timeout)


def toolchain() -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for name in POPPLER_TOOLS:
        executable = shutil.which(name)
        version = "unavailable"
        if executable:
            try:
                result = run_command([executable, "-v"], timeout=10)
                text = (result.stdout + "\n" + result.stderr).strip()
                version = next((line.strip() for line in text.splitlines() if line.strip()), "version-unreported")
            except (OSError, subprocess.SubprocessError):
                version = "version-unreported"
        found[name] = {"path": executable or "", "version": version}
    return found


def audit_docx(path: Path) -> dict[str, Any]:
    """Check the DOCX package shell without expanding every large media item."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            missing = [part for part in REQUIRED_DOCX_PARTS if part not in names]
            if missing:
                return {"status": "fail", "missing_parts": missing, "media_count": 0}
            # Parse only the small XML control parts. A full ZipFile.testzip()
            # would decompress every embedded figure on each incremental run.
            ElementTree.fromstring(archive.read("[Content_Types].xml"))
            ElementTree.fromstring(archive.read("word/document.xml"))
            media = [name for name in names if name.startswith("word/media/") and not name.endswith("/")]
            return {
                "status": "pass",
                "missing_parts": [],
                "media_count": len(media),
                "package_part_count": len(names),
                "full_crc_scan": "not_run_for_incremental_speed",
            }
    except (OSError, zipfile.BadZipFile, KeyError, ElementTree.ParseError) as exc:
        return {"status": "fail", "error": f"{type(exc).__name__}: {exc}"}


def parse_pdf_page_count(pdfinfo_text: str) -> int | None:
    match = re.search(r"^Pages:\s+(\d+)\s*$", pdfinfo_text, re.MULTILINE)
    return int(match.group(1)) if match else None


def split_pages(text: str) -> list[str]:
    pages = text.split("\f")
    while pages and not pages[-1].strip():
        pages.pop()
    return pages


def parse_image_inventory(text: str) -> dict[str, list[dict[str, Any]]]:
    """Parse Poppler's `pdfimages -list` rows, grouped by PDF page."""
    by_page: dict[str, list[dict[str, Any]]] = {}
    for line in text.splitlines():
        cells = line.split()
        if len(cells) < 4 or not cells[0].isdigit() or not cells[1].isdigit():
            continue
        if cells[2] not in {"image", "mask", "smask"}:
            continue
        page = cells[0]
        # Object IDs, byte size, and compression ratio are omitted because
        # they can change during an equivalent re-export. Pixel dimensions,
        # colour/component data, and effective PPI are stable review signals.
        stable = cells[2:10] + cells[12:14]
        record: dict[str, Any] = {"row": int(cells[1]), "signature": stable}
        if len(cells) >= 14:
            record.update({"width": cells[3], "height": cells[4], "x_ppi": cells[12], "y_ppi": cells[13]})
        by_page.setdefault(page, []).append(record)
    return by_page


def render_thumbnail_hashes(pdf: Path, executable: str, dpi: int = 36) -> tuple[dict[int, str], str]:
    if not executable:
        return {}, "unavailable"
    try:
        with tempfile.TemporaryDirectory(prefix="docx-pdf-thumbnails-") as temporary:
            prefix = Path(temporary) / "page"
            result = run_command([executable, "-r", str(dpi), "-png", str(pdf), str(prefix)], timeout=300)
            if result.returncode != 0:
                detail = (result.stderr or result.stdout).strip()[-1000:]
                return {}, f"failed: {detail}"
            hashes: dict[int, str] = {}
            for image in Path(temporary).glob("page-*.png"):
                match = re.search(r"-(\d+)\.png$", image.name)
                if match:
                    hashes[int(match.group(1))] = sha256_file(image)
            return hashes, "pass" if hashes else "failed: no page thumbnails produced"
    except (OSError, subprocess.SubprocessError) as exc:
        return {}, f"failed: {type(exc).__name__}: {exc}"


def build_page_signatures(
    text: str,
    image_inventory: dict[str, list[dict[str, Any]]],
    page_count: int | None,
    visual_hashes: dict[int, str] | None = None,
) -> list[dict[str, Any]]:
    text_pages = split_pages(text)
    count = page_count or len(text_pages)
    visual_hashes = visual_hashes or {}
    signatures: list[dict[str, Any]] = []
    for number in range(1, count + 1):
        page_text = text_pages[number - 1] if number <= len(text_pages) else ""
        images = image_inventory.get(str(number), [])
        text_hash = sha256_text(page_text)
        image_hash = sha256_text(json.dumps(images, sort_keys=True, ensure_ascii=False))
        visual_hash = visual_hashes.get(number)
        signatures.append({
            "page": number,
            "text_sha256": text_hash,
            "image_sha256": image_hash,
            "thumbnail_sha256": visual_hash,
            "signature_sha256": sha256_text(text_hash + image_hash + (visual_hash or "")),
            "embedded_image_count": len(images),
        })
    return signatures


def collect_pdf_audit(path: Path, tools: dict[str, dict[str, str]]) -> dict[str, Any]:
    output: dict[str, Any] = {"status": "partial", "page_count": None, "page_signatures": [], "image_inventory": {}, "errors": []}
    pdfinfo = tools["pdfinfo"]["path"]
    pdftotext = tools["pdftotext"]["path"]
    pdfimages = tools["pdfimages"]["path"]
    pdfinfo_text = ""
    extracted_text = ""
    image_inventory: dict[str, list[dict[str, Any]]] = {}
    completed = 0
    checks = [("pdfinfo", [pdfinfo, str(path)]),
              ("pdftotext", [pdftotext, "-layout", "-enc", "UTF-8", str(path), "-"]),
              ("pdfimages", [pdfimages, "-list", str(path)])]
    results: dict[str, subprocess.CompletedProcess[str]] = {}
    for name, command in checks:
        if not command[0]:
            output["errors"].append(f"{name} unavailable")
            continue
        try:
            result = run_command(command)
            if result.returncode != 0:
                detail = (result.stderr or result.stdout).strip()[-1000:]
                output["errors"].append(f"{name} exited {result.returncode}: {detail}")
                continue
            results[name] = result
            completed += 1
        except (OSError, subprocess.SubprocessError) as exc:
            output["errors"].append(f"{name}: {type(exc).__name__}: {exc}")
    if "pdfinfo" in results:
        pdfinfo_text = results["pdfinfo"].stdout
        output["page_count"] = parse_pdf_page_count(pdfinfo_text)
        if output["page_count"] is None:
            output["errors"].append("pdfinfo did not report a page count")
    if "pdftotext" in results:
        extracted_text = results["pdftotext"].stdout
        output["text_sha256"] = sha256_text(extracted_text)
    if "pdfimages" in results:
        image_inventory = parse_image_inventory(results["pdfimages"].stdout)
        output["image_inventory"] = image_inventory
        all_ppi: list[float] = []
        for records in image_inventory.values():
            for record in records:
                for key in ("x_ppi", "y_ppi"):
                    with contextlib.suppress(KeyError, TypeError, ValueError):
                        all_ppi.append(float(record[key]))
        output["raster_image_count"] = sum(len(records) for records in image_inventory.values())
        output["minimum_effective_raster_ppi"] = min(all_ppi) if all_ppi else None
        output["effective_ppi_scope"] = "embedded raster images only; vector content is not measured"
    if "pdftotext" in results and "pdfimages" in results:
        visual_hashes, visual_status = render_thumbnail_hashes(path, tools["pdftoppm"]["path"])
        output["thumbnail_status"] = visual_status
        output["page_signatures"] = build_page_signatures(
            extracted_text, image_inventory, output["page_count"], visual_hashes
        )
    else:
        output["thumbnail_status"] = "unavailable because page text or image inventory was not produced"
    if completed == len(checks) and output["page_count"] is not None:
        output["status"] = "pass"
    return output


def cache_key(pdf_sha256: str, tools: dict[str, dict[str, str]]) -> str:
    payload = {"schema_version": SCHEMA_VERSION, "pdf_sha256": pdf_sha256, "tools": tools}
    return sha256_text(json.dumps(payload, sort_keys=True, ensure_ascii=False))


def compare_page_signatures(
    baseline: list[dict[str, Any]],
    current: list[dict[str, Any]],
    *,
    compare_visual: bool,
) -> tuple[list[int], list[int]]:
    def signature(row: dict[str, Any]) -> str:
        value = row.get("text_sha256", "") + row.get("image_sha256", "")
        if compare_visual and row.get("thumbnail_sha256"):
            value += row["thumbnail_sha256"]
        return sha256_text(value)

    old = {int(row["page"]): signature(row) for row in baseline}
    new = {int(row["page"]): signature(row) for row in current}
    changed = [page for page in sorted(new) if old.get(page) != new[page]]
    removed = [page for page in sorted(old) if page not in new]
    return changed, removed


def load_baseline(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("baseline manifest schema is not supported")
    pdf_input = data.get("inputs", {}).get("pdf", {})
    baseline_pdf = Path(pdf_input.get("path", ""))
    if not baseline_pdf.is_file() or sha256_file(baseline_pdf) != pdf_input.get("sha256"):
        raise ValueError("baseline PDF is missing or its hash no longer matches the manifest")
    return data


def render_page(pdf: Path, page: int, destination: Path, dpi: int, executable: str) -> dict[str, Any]:
    destination.mkdir(parents=True, exist_ok=True)
    stem = destination / f"{pdf.stem}-page-{page:04d}"
    result = run_command([
        executable, "-f", str(page), "-l", str(page), "-r", str(dpi),
        "-png", "-singlefile", str(pdf), str(stem),
    ])
    image = stem.with_suffix(".png")
    if result.returncode != 0 or not image.is_file():
        detail = (result.stderr or result.stdout).strip()[-1000:]
        return {"pdf": str(pdf), "page": page, "status": "fail", "error": detail}
    return {"pdf": str(pdf), "page": page, "status": "rendered", "path": str(image), "sha256": sha256_file(image)}


def markdown_report(report: dict[str, Any]) -> str:
    changed = report.get("page_changes", {})
    checks = report.get("checks", {})
    lines = [
        "# Incremental DOCX/PDF Audit",
        "",
        f"- Run: `{report['run_id']}`",
        f"- Profile: `{report['profile']}`",
        f"- DOCX SHA-256: `{report['inputs']['docx']['sha256']}`",
        f"- PDF SHA-256: `{report['inputs']['pdf']['sha256']}`",
        f"- DOCX package check: `{checks['docx'].get('status', 'unknown')}`",
        f"- PDF check: `{checks['pdf'].get('status', 'unknown')}`; pages: `{checks['pdf'].get('page_count', 'unknown')}`",
        f"- Thumbnail diff: `{checks['pdf'].get('thumbnail_status', 'unknown')}`",
        f"- PDF audit cache: `{'hit' if report['cache']['pdf_audit_hit'] else 'miss'}`",
        f"- Changed pages: `{changed.get('changed_pages', [])}`",
        f"- Removed pages: `{changed.get('removed_pages', [])}`",
        f"- Low-resolution page-diff thumbnails used: `{report['pairing'].get('visual_thumbnail_diff_used', False)}`",
        f"- PDF may be stale relative to DOCX: `{report['pairing']['pdf_may_be_stale']}`",
        f"- Release gate: `{report['release_gate']['status']}`",
        "",
        "## Stage Timings",
        "",
        "| Stage | Milliseconds | Cache |",
        "|---|---:|---|",
    ]
    for name, value in report["timings_ms"].items():
        lines.append(f"| {name} | {value} | {report['cache'].get(name, 'not_applicable')} |")
    lines.extend(["", "## Review Boundary", "", report["release_gate"]["message"], ""])
    if checks["pdf"].get("errors"):
        lines.extend(["## Unavailable or Failed PDF Checks", ""])
        lines.extend(f"- {error}" for error in checks["pdf"]["errors"])
        lines.append("")
    if report.get("rendered_pages"):
        lines.extend(["## Changed Page Previews", ""])
        for item in report["rendered_pages"]:
            if "page" in item:
                lines.append(f"- page {item['page']}: `{item.get('path', item.get('error', item.get('status', 'render failed')))}`")
            else:
                lines.append(f"- {item.get('status', 'note')}: {item.get('reason', item.get('error', 'no details'))}")
        lines.append("")
    return "\n".join(lines)


def run_audit(
    docx: Path,
    pdf: Path,
    output_dir: Path,
    *,
    profile: str = "revision",
    baseline_manifest: Path | None = None,
    render_changed_pages: bool = True,
    dpi: int = 150,
) -> dict[str, Any]:
    docx = docx.resolve()
    pdf = pdf.resolve()
    output_dir = output_dir.resolve()
    if not docx.is_file() or not pdf.is_file():
        raise FileNotFoundError("both --docx and --pdf must identify existing files")
    if profile not in {"revision", "release"}:
        raise ValueError("profile must be revision or release")
    output_dir.mkdir(parents=True, exist_ok=True)
    timings: dict[str, int] = {}
    cache_flags: dict[str, Any] = {"pdf_audit_hit": False}
    started = time.perf_counter()
    docx_sha = sha256_file(docx)
    pdf_sha = sha256_file(pdf)
    timings["input_hashes"] = round((time.perf_counter() - started) * 1000)

    started = time.perf_counter()
    docx_audit = audit_docx(docx)
    timings["docx_structure"] = round((time.perf_counter() - started) * 1000)

    started = time.perf_counter()
    tools = toolchain()
    timings["tool_fingerprint"] = round((time.perf_counter() - started) * 1000)
    key = cache_key(pdf_sha, tools)
    cache_path = output_dir / "audit-cache.json"
    cached: dict[str, Any] = {}
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            cached = {}
    if cached.get("key") == key:
        pdf_audit = cached["pdf_audit"]
        cache_flags["pdf_audit_hit"] = True
        timings["pdf_audit"] = 0
    else:
        started = time.perf_counter()
        pdf_audit = collect_pdf_audit(pdf, tools)
        timings["pdf_audit"] = round((time.perf_counter() - started) * 1000)
        atomic_write(cache_path, json.dumps({"key": key, "pdf_audit": pdf_audit}, ensure_ascii=False, indent=2) + "\n")

    baseline: dict[str, Any] | None = None
    baseline_status = "not_provided"
    changed_pages: list[int] = []
    removed_pages: list[int] = []
    pairing = {"pdf_may_be_stale": "unknown", "status": "not_proven"}
    if baseline_manifest:
        started = time.perf_counter()
        baseline = load_baseline(baseline_manifest.resolve())
        timings["baseline_validation_and_diff"] = round((time.perf_counter() - started) * 1000)
        baseline_status = "valid"
        old_docx = baseline["inputs"]["docx"]["sha256"]
        old_pdf = baseline["inputs"]["pdf"]["sha256"]
        compare_visual = (
            baseline.get("tools", {}).get("pdftoppm") == tools.get("pdftoppm")
            and pdf_audit.get("thumbnail_status") == "pass"
        )
        pairing = {
            "status": "same_pair_hashes" if old_docx == docx_sha and old_pdf == pdf_sha else "changed_pair_user_supplied",
            "pdf_may_be_stale": old_docx != docx_sha and old_pdf == pdf_sha,
            "visual_thumbnail_diff_used": compare_visual,
            "note": "matching hashes identify unchanged artifacts; a changed DOCX/PDF pairing still relies on the recorded Word/WPS export process",
        }
        changed_pages, removed_pages = compare_page_signatures(
            baseline.get("checks", {}).get("pdf", {}).get("page_signatures", []),
            pdf_audit.get("page_signatures", []),
            compare_visual=compare_visual,
        )
    else:
        timings["baseline_validation_and_diff"] = 0

    rendered: list[dict[str, Any]] = []
    render_tool = tools["pdftoppm"]["path"]
    if baseline and render_changed_pages and changed_pages and render_tool:
        baseline_pdf = Path(baseline["inputs"]["pdf"]["path"])
        if not pairing["pdf_may_be_stale"]:
            started = time.perf_counter()
            preview_dir = output_dir / "changed-page-previews"
            for page in changed_pages:
                if page > len(baseline.get("checks", {}).get("pdf", {}).get("page_signatures", [])):
                    rendered.append({"page": page, "status": "new_page_requires_current_render"})
                else:
                    rendered.append(render_page(baseline_pdf, page, preview_dir / "baseline", dpi, render_tool))
                rendered.append(render_page(pdf, page, preview_dir / "current", dpi, render_tool))
            timings["changed_page_rendering"] = round((time.perf_counter() - started) * 1000)
        else:
            rendered.append({"status": "skipped", "reason": "PDF hash is unchanged while DOCX changed; export a fresh PDF first"})
            timings["changed_page_rendering"] = 0
    else:
        timings["changed_page_rendering"] = 0
        if changed_pages and not render_tool:
            rendered.append({"status": "unavailable", "reason": "pdftoppm is not installed"})

    run_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "-" + pdf_sha[:8]
    release_message = (
        "Full visual inspection of every page is still required. This helper never marks pages reviewed or the release gate passed; run the existing Stage 12 institutional and academic audit, complete the hash-bound page review, and record the final go/no-go."
        if profile == "release"
        else "This revision pass only identifies changed pages for focused review. It does not establish final readiness; a release run still requires complete visual inspection of every page and the existing Stage 11/12 gates."
    )
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "profile": profile,
        "inputs": {
            "docx": {"path": str(docx), "sha256": docx_sha},
            "pdf": {"path": str(pdf), "sha256": pdf_sha},
        },
        "tools": tools,
        "checks": {"docx": docx_audit, "pdf": pdf_audit},
        "cache": cache_flags,
        "baseline": {"status": baseline_status, "manifest": str(baseline_manifest.resolve()) if baseline_manifest else ""},
        "page_changes": {"changed_pages": changed_pages, "removed_pages": removed_pages},
        "pairing": pairing,
        "rendered_pages": rendered,
        "timings_ms": timings,
        "release_gate": {
            "status": "pending_existing_gates",
            "manual_visual_review_required": True,
            "full_page_review_complete": False,
            "reviewed_pages": [],
            "message": release_message,
        },
    }
    json_content = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    run_dir = output_dir / "runs"
    atomic_write(run_dir / f"{run_id}.json", json_content)
    atomic_write(run_dir / f"{run_id}.md", markdown_report(report))
    atomic_write(output_dir / "latest.json", json_content)
    atomic_write(output_dir / "latest.md", markdown_report(report))
    timing_record = {"run_id": run_id, "timings_ms": timings, "cache": cache_flags, "inputs": report["inputs"]}
    with (output_dir / "timings.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(timing_record, ensure_ascii=False) + "\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Cached DOCX/PDF audit with changed-page previews; never grants release approval.")
    parser.add_argument("--docx", required=True, help="candidate DOCX exported to the paired PDF")
    parser.add_argument("--pdf", required=True, help="Word/WPS-exported candidate PDF")
    parser.add_argument("--output-dir", required=True, help="audit cache and report directory")
    parser.add_argument("--profile", choices=("revision", "release"), default="revision")
    parser.add_argument("--baseline-manifest", help="prior run JSON manifest; its PDF hash/path must still match")
    parser.add_argument("--dpi", type=int, default=150, help="preview DPI for changed pages (default: 150)")
    parser.add_argument("--no-render", action="store_true", help="report changed pages without rendering previews")
    parser.add_argument("--json", action="store_true", help="print the machine-readable result")
    args = parser.parse_args()
    if args.dpi < 72 or args.dpi > 600:
        parser.error("--dpi must be between 72 and 600")
    try:
        report = run_audit(
            Path(args.docx), Path(args.pdf), Path(args.output_dir), profile=args.profile,
            baseline_manifest=Path(args.baseline_manifest) if args.baseline_manifest else None,
            render_changed_pages=not args.no_render, dpi=args.dpi,
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.exit(2, f"audit failed: {exc}\n")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"Incremental audit: DOCX={report['checks']['docx']['status']}, PDF={report['checks']['pdf']['status']}")
        print(f"Changed pages: {report['page_changes']['changed_pages']}; PDF cache: {'hit' if report['cache']['pdf_audit_hit'] else 'miss'}")
        print("Release gate: pending existing full-page and academic/institutional checks")
        print(f"Report: {Path(args.output_dir).resolve() / 'latest.md'}")
    return 0 if report["checks"]["docx"]["status"] == "pass" and report["checks"]["pdf"]["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
