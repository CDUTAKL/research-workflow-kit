from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.recompute_prediction_metrics import Prediction, compare_models

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "recompute_prediction_metrics.py"
REPO = Path(__file__).resolve().parents[1]


class RecomputePredictionMetricsTests(unittest.TestCase):
    def write_predictions(self, root: Path, rows: list[dict[str, str]]) -> Path:
        path = root / "predictions.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["sample_id", "model_id", "y_true", "y_pred", "cluster_id"])
            writer.writeheader()
            writer.writerows(rows)
        return path

    def run_script(self, predictions: Path, output: Path, *flags: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--input",
                str(predictions),
                "--out",
                str(output),
                "--baseline-model",
                "baseline",
                "--candidate-model",
                "candidate",
                "--bootstrap-resamples",
                "300",
                "--seed",
                "17",
                *flags,
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_recomputes_paired_metrics_and_cluster_bootstrap_interval(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            predictions = self.write_predictions(
                root,
                [
                    {"sample_id": "s1", "model_id": "baseline", "y_true": "0", "y_pred": "0", "cluster_id": "d1"},
                    {"sample_id": "s1", "model_id": "candidate", "y_true": "0", "y_pred": "1", "cluster_id": "d1"},
                    {"sample_id": "s2", "model_id": "baseline", "y_true": "2", "y_pred": "2", "cluster_id": "d1"},
                    {"sample_id": "s2", "model_id": "candidate", "y_true": "2", "y_pred": "1", "cluster_id": "d1"},
                    {"sample_id": "s3", "model_id": "baseline", "y_true": "3", "y_pred": "1", "cluster_id": "d2"},
                    {"sample_id": "s3", "model_id": "candidate", "y_true": "3", "y_pred": "2", "cluster_id": "d2"},
                    {"sample_id": "s4", "model_id": "baseline", "y_true": "4", "y_pred": "4", "cluster_id": "d2"},
                    {"sample_id": "s4", "model_id": "candidate", "y_true": "4", "y_pred": "2", "cluster_id": "d2"},
                ],
            )
            output = root / "recomputed.json"

            result = self.run_script(predictions, output)

            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["input_sha256"], hashlib.sha256(predictions.read_bytes()).hexdigest())
            self.assertEqual(report["verification"], {"input": "computed", "protocol": "not_supplied"})
            self.assertAlmostEqual(report["models"]["baseline"]["mae"], 0.5)
            comparison = report["comparison"]
            self.assertAlmostEqual(comparison["mae"]["delta_candidate_minus_baseline"], 0.75)
            self.assertEqual(comparison["mae"]["resampling_unit"], "cluster_id")
            self.assertEqual(comparison["mae"]["bootstrap_resamples"], 300)
            self.assertEqual(len(comparison["mae"]["confidence_interval_95"]), 2)

    def evidence_fixture(self, root: Path) -> tuple[Path, Path, Path]:
        predictions = root / "pairs.csv"
        predictions.write_bytes(
            b"\xef\xbb\xbfsample_id,model_id,y_true,y_pred,cluster_id\r\n"
            b"s1,baseline,10,11,A\r\ns1,candidate,10,10.5,A\r\n"
            b"s2,baseline,20,18,B\r\ns2,candidate,20,21,B\r\n"
        )
        protocol = root / "protocol.json"
        protocol.write_text('{"split":"held-out"}\n', encoding="utf-8")
        return predictions, protocol, root / "metrics.json"

    def test_verifies_exact_csv_and_protocol_bytes_and_detects_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            predictions, protocol, output = self.evidence_fixture(Path(tmp))
            csv_hash = hashlib.sha256(predictions.read_bytes()).hexdigest()
            protocol_hash = hashlib.sha256(protocol.read_bytes()).hexdigest()
            args = ("--input-sha256", csv_hash.upper(), "--protocol-file", str(protocol), "--protocol-sha256", protocol_hash)
            result = self.run_script(predictions, output, *args)
            self.assertEqual(result.returncode, 0, result.stderr)
            saved = output.read_bytes()
            report = json.loads(saved)
            self.assertEqual(report["input_sha256"], csv_hash)
            self.assertEqual(report["protocol_sha256"], protocol_hash)
            self.assertEqual(report["protocol_file"], str(protocol))
            self.assertEqual(report["verification"], {"input": "verified", "protocol": "verified"})
            for path, role in ((protocol, "protocol"), (predictions, "input")):
                with self.subTest(role=role):
                    original = path.read_bytes()
                    path.write_bytes(original + b"\n")
                    result = self.run_script(predictions, output, *args)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(f"{role} SHA-256 mismatch", result.stderr)
                    self.assertEqual(output.read_bytes(), saved)
                    path.write_bytes(original)

    def test_distinguishes_unverified_declarations_from_computed_hashes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            predictions, protocol, output = self.evidence_fixture(Path(tmp))
            for flags, status in (
                (("--protocol-sha256", "f" * 64), "declared_only"),
                (("--protocol-file", str(protocol)), "computed"),
            ):
                result = self.run_script(predictions, output, *flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(output.read_bytes())
                self.assertEqual(report["verification"]["protocol"], status)
                if status == "computed":
                    self.assertEqual(report["protocol_sha256"], hashlib.sha256(protocol.read_bytes()).hexdigest())
                else:
                    self.assertIn("unverified", result.stderr)

    def test_rejects_malformed_hashes_unreadable_protocol_and_overwrites(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            predictions, protocol, output = self.evidence_fixture(root)
            empty = root / "empty.txt"
            empty.touch()
            for flags in (
                ("--protocol-sha256", "abc"), ("--protocol-sha256", "x" * 64),
                ("--input-sha256", "a" * 63), ("--input-sha256", ""),
                ("--protocol-file", str(empty)), ("--protocol-file", str(root)),
                ("--protocol-file", str(root / "missing.json")),
            ):
                with self.subTest(flags=flags):
                    result = self.run_script(predictions, output, *flags)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(output.exists())
                    self.assertNotIn("Traceback", result.stderr)
            for path in (protocol, predictions):
                saved = path.read_bytes()
                result = self.run_script(predictions, path, "--protocol-file", str(protocol))
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(path.read_bytes(), saved)

    def test_rejects_duplicate_keys_columns_and_nonfinite_predictions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            predictions, _, output = self.evidence_fixture(Path(tmp))
            original = predictions.read_bytes()
            for csv_data, message in (
                (original + b"s1,baseline,10,12,A\r\n", "duplicate sample/model pair"),
                (original.replace(b"cluster_id", b"y_pred"), "duplicate column names"),
                (original.replace(b"11,A", b"11,A,extra"), "extra columns"),
                (original.replace(b"10,11", b"nan,11"), "must be finite"),
                (original.replace(b"10,11", b"10,inf"), "must be finite"),
            ):
                with self.subTest(csv_data=csv_data):
                    predictions.write_bytes(csv_data)
                    result = self.run_script(predictions, output)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(message, result.stderr)
                    self.assertFalse(output.exists())

    def test_direct_comparison_cannot_overwrite_a_duplicate_sample(self) -> None:
        row = Prediction("s1", "base", 0.0, 1.0, "A")
        with self.assertRaisesRegex(ValueError, "duplicate sample/model pair"):
            compare_models([row, row], "base", "new", "cluster", 500, 42)
        with self.assertRaisesRegex(ValueError, "must be finite"):
            compare_models([Prediction("s1", "base", 0.0, float("nan"), "A")], "base", "new", "cluster", 500, 42)

    def test_rejects_comparison_when_model_samples_do_not_match(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            predictions = self.write_predictions(
                root,
                [
                    {"sample_id": "s1", "model_id": "baseline", "y_true": "0", "y_pred": "0", "cluster_id": "d1"},
                    {"sample_id": "s2", "model_id": "baseline", "y_true": "2", "y_pred": "2", "cluster_id": "d2"},
                    {"sample_id": "s1", "model_id": "candidate", "y_true": "0", "y_pred": "1", "cluster_id": "d1"},
                    {"sample_id": "s3", "model_id": "candidate", "y_true": "3", "y_pred": "1", "cluster_id": "d2"},
                ],
            )

            result = self.run_script(predictions, root / "recomputed.json")

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("same sample IDs", result.stderr)
            self.assertFalse((root / "recomputed.json").exists())

    def test_project_initialization_copies_quality_templates_and_recompute_script(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "smoke-project"
            result = subprocess.run(
                [sys.executable, str(REPO / "init_research_workflow.py"), "--project", str(project)],
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            integrity = project / "docs/thesis/experiment-integrity-checklist.md"
            final_audit = project / "docs/thesis/final-audit.md"
            self.assertIn("Test-Set Access Log", integrity.read_text(encoding="utf-8"))
            self.assertIn("verified_closed", final_audit.read_text(encoding="utf-8"))
            self.assertTrue((project / "scripts/recompute_prediction_metrics.py").is_file())


if __name__ == "__main__":
    unittest.main()
