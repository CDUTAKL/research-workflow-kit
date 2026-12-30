"""Small, deterministic tests exercise the runner without a field dataset or GPUs."""

import csv
import gzip
import hashlib
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from scripts import run_exp108_standard_baselines as runner


class StandardBaselineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.config = {
            "experiment_id": "EXP-108-synthetic",
            "seed": 23,
            "methods": ["persistence"],
            "features": {"event_flag_as_input": False, "causal_policy": "past only"},
            "cache": {"history_steps": 2, "horizon_steps": 2},
            "graph": {"test_statistics_forbidden": True},
        }
        self.cache = SimpleNamespace(
            history_steps=2,
            horizon_steps=2,
            nodes=["A", "B"],
            timestamps=list(range(11)),
            event_feature_names=["active_count", "access_count"],
            event_features=np.zeros((11, 2, 2)),
            load=np.array([[t, t * 2] for t in range(11)], dtype=float),
            split_indices={"train": [2, 3], "validation": [5], "test": [8]},
        )
        self.cache.event_features[9, 0, 0] = 1
        self.cache.event_features[10, 1, 1] = 1
        self.cache.load[10, 0] = 0

    def run_cli(self, *argv):
        with (
            patch.object(runner, "load_experiment_config", return_value=self.config),
            patch.object(runner, "_load_or_build_cache", return_value=self.cache),
            patch.object(sys, "argv", ["experiment", "--config", "fixture", "--out", str(self.root), *argv]),
            redirect_stdout(StringIO()),
        ):
            runner.main()

    def test_persistence_predictions_metrics_and_final_checksums(self):
        self.run_cli()
        self.assertEqual((self.root / "exit_code.txt").read_text().strip(), "0")
        metrics = json.loads((self.root / "metrics.json").read_text())["methods"]["persistence"]
        self.assertEqual(metrics["global"]["MAE"], (1 + 2 + 8 + 4) / 4)
        self.assertEqual(metrics["inactive_zero_load"]["count"], 1)
        self.assertIsNone(metrics["inactive_zero_load"]["WAPE"])
        self.assertEqual(metrics["event_window"]["count"], 1)
        self.assertEqual(metrics["active_stable"]["count"], 1)
        self.assertEqual(metrics["horizons"]["2"]["MAE"], 6)
        with gzip.open(self.root / "persistence/predictions.csv.gz", "rt", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([float(row["prediction"]) for row in rows], [8, 16, 8, 16])
        checksums = (self.root / "checksums.sha256").read_text().splitlines()
        self.assertTrue(any(Path(line.split("  ", 1)[1]) == Path("logs/train.log") for line in checksums))
        for row in checksums:
            digest, path = row.split("  ", 1)
            self.assertEqual(digest, hashlib.sha256((self.root / path).read_bytes()).hexdigest(), path)

    def test_validation_cannot_mark_training_complete(self):
        self.run_cli("--contract-only")
        self.assertEqual(json.loads((self.root / "manifest.json").read_text())["status"], "contract_only")
        self.assertFalse((self.root / "persistence").exists())
        with self.assertRaisesRegex(SystemExit, "unsupported methods"):
            self.run_cli("--methods", "unknown")

    def test_illegal_future_input_or_bad_split_stops_run(self):
        self.cache.history_steps += 1
        self.cache.horizon_steps += 1
        self.cache.split_indices["validation"] = []
        self.config["features"]["event_flag_as_input"] = True
        self.config["graph"]["test_statistics_forbidden"] = False
        with self.assertRaisesRegex(ValueError, "history_steps .*horizon_steps .*future event .*guard .*empty split"):
            self.run_cli()
        self.assertFalse((self.root / "manifest.json").exists())

    def test_training_graph_is_independent_of_test_values(self):
        expected = runner._train_adjacency(self.cache, 1)
        self.cache.load[4:] = self.cache.load[4:, ::-1] * -100
        np.testing.assert_array_equal(expected, runner._train_adjacency(self.cache, 1))
        np.testing.assert_allclose(expected, np.full((2, 2), 0.5), rtol=1e-6)

    def test_unavailable_optional_dependencies_are_explicit(self):
        with patch.object(runner, "torch", None), patch.object(runner, "lgb", None):
            with self.assertRaisesRegex(SystemExit, "PyTorch"):
                runner._require_dependencies(["gru"])
            with self.assertRaisesRegex(SystemExit, "LightGBM"):
                runner._require_dependencies(["lightgbm"])
