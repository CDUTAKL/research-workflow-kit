from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts import incremental_docx_pdf_audit as audit

TOOLS = {
    name: {"path": f"/mock/{name}" if name == "pdftoppm" else "", "version": "mock"}
    for name in audit.POPPLER_TOOLS
}
TOOLS["pdftoppm"]["path"] = ""


def write_docx(path: Path, marker: str = "") -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", f"<document>{marker}</document>")
        archive.writestr("word/media/figure.png", b"image")


def pdf_audit(pages: list[str]) -> dict[str, object]:
    return {
        "status": "pass",
        "page_count": len(pages),
        "page_signatures": [
            {
                "page": i + 1,
                "text_sha256": audit.sha256_text(text),
                "image_sha256": audit.sha256_text("[]"),
                "thumbnail_sha256": None,
                "signature_sha256": audit.sha256_text(text + audit.sha256_text("[]")),
                "embedded_image_count": 0,
            }
            for i, text in enumerate(pages)
        ],
        "image_inventory": {},
        "errors": [],
        "thumbnail_status": "unavailable",
    }


class IncrementalDocxPdfAuditTests(unittest.TestCase):
    def test_docx_package_check_reads_required_parts_and_media_count(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "candidate.docx"
            write_docx(path)
            result = audit.audit_docx(path)
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["media_count"], 1)
        self.assertEqual(result["full_crc_scan"], "not_run_for_incremental_speed")

    def test_image_inventory_extracts_effective_ppi_without_object_ids(self) -> None:
        text = "page num type width height color comp bpc enc interp object ID x-ppi y-ppi size ratio\n1 0 image 1200 800 rgb 3 8 jpeg no 21 0 900 600 80K 2.0%"
        inventory = audit.parse_image_inventory(text)
        self.assertEqual(inventory["1"][0]["x_ppi"], "900")
        self.assertEqual(inventory["1"][0]["y_ppi"], "600")
        self.assertNotIn("object", inventory["1"][0])

    def test_page_diff_can_use_thumbnail_for_layout_only_change(self) -> None:
        old = [{"page": 1, "text_sha256": "same", "image_sha256": "same", "thumbnail_sha256": "old"}]
        new = [{"page": 1, "text_sha256": "same", "image_sha256": "same", "thumbnail_sha256": "new"}]
        self.assertEqual(audit.compare_page_signatures(old, new, compare_visual=True), ([1], []))
        self.assertEqual(audit.compare_page_signatures(old, new, compare_visual=False), ([], []))

    def test_pdf_audit_cache_records_timings_and_never_passes_release_gate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            docx = root / "candidate.docx"
            pdf = root / "candidate.pdf"
            out = root / "audit"
            write_docx(docx)
            pdf.write_bytes(b"pdf-content")
            with patch.object(audit, "toolchain", return_value=TOOLS), patch.object(
                audit, "collect_pdf_audit", return_value=pdf_audit(["page one"])
            ) as collector:
                first = audit.run_audit(docx, pdf, out, profile="revision")
                second = audit.run_audit(docx, pdf, out, profile="release")

            self.assertFalse(first["cache"]["pdf_audit_hit"])
            self.assertEqual(first["pairing"]["pdf_may_be_stale"], "unknown")
            self.assertTrue(second["cache"]["pdf_audit_hit"])
            self.assertEqual(collector.call_count, 1)
            self.assertEqual(second["release_gate"]["status"], "pending_existing_gates")
            self.assertFalse(second["release_gate"]["full_page_review_complete"])
            self.assertTrue((out / "timings.jsonl").is_file())
            self.assertTrue((out / "latest.md").is_file())
            self.assertEqual(len(list((out / "runs").glob("*.json"))), 2)

    def test_baseline_diff_reports_changed_page_and_stale_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            old_docx, new_docx = root / "old.docx", root / "new.docx"
            old_pdf, new_pdf = root / "old.pdf", root / "new.pdf"
            out = root / "audit"
            write_docx(old_docx, "old")
            write_docx(new_docx, "new")
            old_pdf.write_bytes(b"old-pdf")
            new_pdf.write_bytes(b"new-pdf")
            with patch.object(audit, "toolchain", return_value=TOOLS), patch.object(
                audit, "collect_pdf_audit", return_value=pdf_audit(["old page"])
            ):
                baseline = audit.run_audit(old_docx, old_pdf, out)
            baseline_path = out / "runs" / f"{baseline['run_id']}.json"

            with patch.object(audit, "toolchain", return_value=TOOLS), patch.object(
                audit, "collect_pdf_audit", return_value=pdf_audit(["reflowed page"])
            ):
                current = audit.run_audit(new_docx, new_pdf, out, baseline_manifest=baseline_path)
            self.assertEqual(current["page_changes"]["changed_pages"], [1])
            self.assertFalse(current["pairing"]["pdf_may_be_stale"])

            # Reusing the old PDF with a changed DOCX is explicitly flagged.
            stale = audit.run_audit(new_docx, old_pdf, out, baseline_manifest=baseline_path)
            self.assertTrue(stale["pairing"]["pdf_may_be_stale"])


if __name__ == "__main__":
    unittest.main()
