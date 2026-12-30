"""Regression fixtures are temporary and synthetic, never thesis results."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from importlib import import_module
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RENDERER = REPO / "skills/research-paper-figures/scripts/nature_plot_templates.py"
EVIDENCE = import_module("skills.research-paper-figures.scripts.figure_evidence")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class FigureEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Font discovery can be costly. Reuse one isolated Matplotlib cache for this suite.
        cache = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cache.cleanup)
        cls.environment = {**os.environ, "MPLCONFIGDIR": os.environ.get("MPLCONFIGDIR", cache.name)}

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sources = self.root / "source"
        self.sources.mkdir()
        self.spec_path = self.sources / "spec.json"
        self.script = self.sources / "generate.py"
        self.script.write_text("from pathlib import Path\nPath('should-not-run').touch()\n", encoding="utf-8")
        self.protocol = self.sources / "protocol.json"
        self.protocol.write_text('{"split":1}', encoding="utf-8")
        self.source = self.sources / "values.json"
        self.out = self.root / "exports" / "figure"
        self.manifest = self.out.with_suffix(".evidence.json")
        self.audit = {
            "experiment_id": "EXP-TEST",
            "metric_definition": "Count in a synthetic fixture",
            "source_data": self.source.name,
            "script_or_notebook": self.script.name,
            "upstream_files": [self.protocol.name],
        }
        self.spec = {
            "figure_id": "FIG-TEST",
            "template": "grouped_bar",
            "claim": "Temporary regression fixture",
            "caption": "Synthetic counts only.",
            "data": {"categories": ["A", "B"], "series": [{"name": "sample", "values": [1, 2]}]},
            "audit": self.audit,
        }
        self.source.write_text(json.dumps(self.spec["data"]), encoding="utf-8")
        self.save_spec()

    def save_spec(self) -> None:
        self.spec_path.write_text(json.dumps(self.spec), encoding="utf-8")

    def render(self, *flags: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(RENDERER), "--spec", "source/spec.json", "--out", "exports/figure", *flags],
            cwd=self.root,
            env=self.environment,
            capture_output=True,
            text=True,
            check=False,
        )

    def collect(self) -> dict:
        return EVIDENCE.collect(self.spec, self.spec_path, RENDERER, self.out.parent)

    def test_missing_paths_allow_preview_but_block_final_before_overwrite(self) -> None:
        self.audit.update(source_data="missing-table.csv", script_or_notebook="missing-script.py")
        self.save_spec()
        result = self.render("--qa-report", "--formats", "svg")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.out.with_suffix(".qa.md").read_text(encoding="utf-8")
        self.assertIn("Draft preview only", report)
        self.assertIn("source_data is missing", report)
        self.assertIn("script_or_notebook is missing", report)
        self.assertIn("| source_data_recorded | review |", report)
        self.assertIn("| script_or_notebook_recorded | review |", report)
        self.assertIn("| final_evidence_check | review |", report)
        with self.assertRaisesRegex(ValueError, "clean final"):
            EVIDENCE.check_evidence(self.manifest, RENDERER)
        saved = self.out.with_suffix(".svg").read_bytes()
        result = self.render("--final")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("source_data is missing", result.stderr)
        self.assertIn("script_or_notebook is missing", result.stderr)
        self.assertEqual(self.out.with_suffix(".svg").read_bytes(), saved)
        self.assertFalse(self.out.with_suffix(".pdf").exists())

    def test_final_exports_are_bound_per_figure_without_executing_a_producer(self) -> None:
        result = self.render("--final")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.root / "should-not-run").exists())
        report = json.loads(self.manifest.read_bytes())
        self.assertEqual(report["binding"], "json_equal")
        self.assertEqual(report["inputs"]["source_data"]["sha256"], digest(self.source))
        self.assertEqual(report["inputs"]["script_or_notebook"]["sha256"], digest(self.script))
        self.assertFalse(report["producer_executed"])
        self.assertEqual(set(report["outputs"]), {"svg", "png", "pdf", "qa.md"})
        for fmt, row in report["outputs"].items():
            self.assertEqual(row["sha256"], digest(self.out.with_suffix(f".{fmt}")))
        (self.sources / "unrelated.txt").write_text("changed", encoding="utf-8")
        checked = subprocess.run(
            [sys.executable, str(RENDERER), "--check-evidence", str(self.manifest)],
            cwd=self.root,
            env=self.environment,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertIn("FRESH", checked.stdout)
        for path in (self.source, self.script, self.protocol, self.spec_path, self.out.with_suffix(".svg")):
            with self.subTest(path=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.assertRaisesRegex(ValueError, "STALE"):
                    EVIDENCE.check_evidence(self.manifest, RENDERER)
                path.unlink()
                with self.assertRaises((ValueError, OSError)):
                    EVIDENCE.check_evidence(self.manifest, RENDERER)
                path.write_bytes(original)
        EVIDENCE.check_evidence(self.manifest, RENDERER)
        absent = report["outputs"].pop("png")
        self.manifest.write_text(json.dumps(report), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "missing final exports"):
            EVIDENCE.check_evidence(self.manifest, RENDERER)
        report["outputs"]["png"] = absent
        del report["inputs"]["upstream_0"]
        self.manifest.write_text(json.dumps(report), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "STALE"):
            EVIDENCE.check_evidence(self.manifest, RENDERER)

    def test_source_digest_value_equality_and_producer_are_checked_independently(self) -> None:
        self.audit["source_data_sha256"] = "a" * 64
        self.audit["script_sha256"] = "not-a-hash"
        self.source.write_text('{"series":[]}', encoding="utf-8")
        self.script.write_text("import !", encoding="utf-8")
        self.save_spec()
        result = self.render("--strict")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("source_data SHA-256 mismatch", result.stderr)
        self.assertIn("script_or_notebook requires a 64-character", result.stderr)
        self.assertIn("frozen JSON data differs", result.stderr)
        self.assertIn("syntax", result.stderr)
        self.assertFalse(self.out.parent.exists())

    def test_existing_project_freshness_reopens_only_the_affected_figure(self) -> None:
        result = self.render("--final", "--formats", "svg")
        self.assertEqual(result.returncode, 0, result.stderr)

        def project_audit(action: str, key: str, *options: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [
                    sys.executable,
                    str(REPO / "scripts/audit_freshness.py"),
                    "--project",
                    str(self.root),
                    action,
                    "--audit-key",
                    key,
                    "--tier",
                    "final",
                    *options,
                ],
                capture_output=True,
                text=True,
                check=False,
            )

        paths = [self.source, self.script, self.protocol, self.spec_path, *self.out.parent.iterdir()]
        inputs = [path.relative_to(self.root).as_posix() for path in paths]
        reviewed = project_audit("record", "FIG-TEST", "--result", "pass", "--files", *inputs)
        self.assertEqual(reviewed.returncode, 0, reviewed.stderr)
        unrelated = project_audit("record", "FIG-OTHER", "--result", "pass", "--files", "source/protocol.json")
        self.assertEqual(unrelated.returncode, 0, unrelated.stderr)
        self.assertEqual(project_audit("check", "FIG-TEST").returncode, 0)
        self.source.write_text("{}\n", encoding="utf-8")
        self.assertEqual(project_audit("check", "FIG-TEST").returncode, 1)
        self.assertEqual(project_audit("check", "FIG-OTHER").returncode, 0)

    def test_image_plate_requires_real_files_per_slot_and_tracks_every_image(self) -> None:
        preview = self.render("--formats", "png")
        self.assertEqual(preview.returncode, 0, preview.stderr)
        image = self.sources / "image.png"
        self.out.with_suffix(".png").replace(image)
        self.spec.update(template="image_plate", data={"rows": 1, "cols": 1, "paths": [image.name]})
        self.source.write_text(json.dumps(self.spec["data"]), encoding="utf-8")
        self.assertIn("scale label", " ".join(self.collect()["issues"]))
        self.spec["style"] = {"scale_bar": False}
        self.save_spec()
        exported = self.render("--final", "--formats", "svg")
        self.assertEqual(exported.returncode, 0, exported.stderr)
        EVIDENCE.check_evidence(self.manifest, RENDERER)
        image.unlink()
        with self.assertRaisesRegex(ValueError, "image_0 is missing"):
            EVIDENCE.check_evidence(self.manifest, RENDERER)

    def test_derived_csv_requires_frozen_data_producer_and_rendered_value_digests(self) -> None:
        table = self.sources / "counts.csv"
        table.write_bytes(b"category,count\nA,1\nB,2\n")
        self.audit["source_data"] = table.name
        issues = " ".join(self.collect()["issues"])
        for field in ("source_data_sha256", "script_sha256", "plot_data_sha256"):
            self.assertIn(field, issues)
        self.audit.update(
            source_data_sha256=digest(table),
            script_sha256=digest(self.script),
            plot_data_sha256=EVIDENCE.data_digest(self.spec["data"]),
        )
        self.assertEqual(self.collect()["issues"], [])
        self.spec["data"]["series"][0]["values"] = [2, 1]
        self.assertIn("plot_data SHA-256 mismatch", self.collect()["issues"])
        table.write_bytes(b"category,count\n")
        self.assertIn("source_data: table contains no rows", self.collect()["issues"])

    def test_restricted_and_remote_need_local_pinned_snapshots(self) -> None:
        for kind, locator in (("restricted", "DATA-LOCAL"), ("remote", "https://example.invalid/snapshot")):
            with self.subTest(kind=kind):
                self.audit.update(source_kind=kind, source_data=locator)
                self.assertIn("authorized source_snapshot", " ".join(self.collect()["issues"]))
                self.audit["source_snapshot"] = self.source.name
                self.assertIn("pin the approved source_snapshot", " ".join(self.collect()["issues"]))
                self.audit["source_data_sha256"] = digest(self.source)
                result = self.collect()
                self.assertEqual(result["issues"], [])
                self.assertNotIn(locator, json.dumps(result))
                del self.audit["source_data_sha256"]
                del self.audit["source_snapshot"]

    def test_inline_requires_provenance_and_digest_and_never_validates_demo_data(self) -> None:
        self.audit.update(source_kind="inline", source_data="EXP-TEST, reviewed extract")
        self.assertTrue(self.collect()["issues"])
        self.audit["source_data_sha256"] = EVIDENCE.data_digest(self.spec["data"])
        self.assertEqual(self.collect()["issues"], [])
        self.audit["source_data"] = "demo inline data"
        self.assertTrue(self.collect()["issues"])
        self.audit["source_data"] = "EXP-TEST"
        self.spec["data"]["series"][0]["values"][0] = 3
        self.assertIn("inline source_data SHA-256 mismatch", self.collect()["issues"])

    def test_unsupported_empty_or_unreviewable_inputs_and_placeholders_block_final(self) -> None:
        for suffix, content in ((".txt", b"unrelated"), (".py", b"# comment"), (".ipynb", b'{"cells":[] }')):
            with self.subTest(suffix=suffix):
                path = self.sources / ("producer" + suffix)
                path.write_bytes(content)
                self.audit["script_or_notebook"] = path.name
                self.assertTrue(self.collect()["issues"])
        notebook = self.sources / "producer.ipynb"
        notebook.write_bytes(b'{"cells":[{"cell_type":"code","source":["x=2"]}]}')
        self.assertEqual(self.collect()["issues"], [])
        for suffix, content in ((".txt", b"unrelated"), (".json", b""), (".json", b'{"x":1,"x":2}')):
            path = self.sources / ("input" + suffix)
            path.write_bytes(content)
            self.audit["source_data"] = path.name
            self.assertTrue(self.collect()["issues"])
        self.audit["source_data"] = self.source.name
        self.spec["template"] = "image_plate"
        self.assertIn("image_plate", " ".join(self.collect()["issues"]))
        self.spec["template"] = "multi_panel"
        self.spec["panels"] = [{"template": "image_plate", "data": {"paths": []}}]
        self.assertIn("panel 1", " ".join(self.collect()["issues"]))

    def test_empty_and_nonfinite_values_cannot_be_silently_dropped(self) -> None:
        for values in ([], [1, "NaN"], ["inf", 2], [1, None]):
            with self.subTest(values=values):
                self.spec["data"]["series"][0]["values"] = values
                self.source.write_text(json.dumps(self.spec["data"]), encoding="utf-8")
                self.assertIn("expected nonempty finite numbers in values", self.collect()["issues"])

    def test_unsupported_format_and_same_path_cannot_overwrite_an_input(self) -> None:
        original = self.source.read_bytes()
        result = self.render("--final", "--formats", "json", "--out", str(self.source.with_suffix("")))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unsupported", result.stderr)
        self.assertEqual(self.source.read_bytes(), original)
        existing = self.sources / "figure.svg"
        existing.write_bytes(b"existing source")
        self.audit["upstream_files"].append(existing.name)
        self.save_spec()
        result = self.render("--final", "--out", str(existing))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("overwrite an input", result.stderr)
        self.assertEqual(existing.read_bytes(), b"existing source")


if __name__ == "__main__":
    unittest.main()
