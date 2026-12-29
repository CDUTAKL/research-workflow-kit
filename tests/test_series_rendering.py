"""Check the data an exported figure actually draws using only synthetic fixtures."""

from __future__ import annotations

import argparse
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

import numpy as np

PLOT = import_module("skills.research-paper-figures.scripts.nature_plot_templates")
EVIDENCE = PLOT.figure_evidence
RENDERER = Path(PLOT.__file__)


def curves(count: int, kind: str = "line_trend") -> dict:
    return {
        "template": kind,
        "style": {"colors": ["#245B8F", "#B85C58"]},
        "data": {
            "x": [0.1, 0.3, 0.7],
            "series": [{"name": f"sample-{j:02}", "values": [j, j + 0.25, j + 0.5]} for j in range(1, count + 1)],
        },
    }


class SeriesRenderingTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "prepare.py").write_text("x = [0.1, 0.3, 0.7]\n", encoding="utf-8")
        self.args = argparse.Namespace(
            spec=self.root / "spec.json", out=self.root / "result", formats="svg,png", final=True, qa_report=True
        )

    def save(self, chart: dict) -> None:
        spec = {
            "figure_id": "FIG-SERIES",
            "claim": "Check each synthetic series.",
            "caption": "Synthetic regression fixture only.",
            "audit": {
                "experiment_id": "EXP-SERIES",
                "metric_definition": "Synthetic counts",
                "source_data": "frozen.json",
                "script_or_notebook": "prepare.py",
            },
            **chart,
        }
        key = "panels" if "panels" in chart else "data"
        (self.root / "frozen.json").write_text(json.dumps(spec[key]), encoding="utf-8")
        self.args.spec.write_text(json.dumps(spec), encoding="utf-8")

    def test_all_line_and_threshold_series_reach_the_axes_even_with_a_short_palette(self) -> None:
        for count in (1, 8, 9, 17):
            for layout, kind in (
                ("multi_panel", "line_trend"),
                ("asymmetric_hero", "line_trend"),
                ("asymmetric_hero", "threshold_curve"),
                ("multi_panel_asymmetric", "threshold_curve"),
            ):
                with self.subTest(layout=layout, kind=kind, count=count):
                    panel = curves(count, kind)
                    chart = {"template": layout, "panels": [panel]}
                    if layout == "multi_panel_asymmetric":
                        chart.update(template="multi_panel", style={"layout": "asymmetric"})
                    fig, (ax,) = PLOT.RENDERERS[chart["template"]](chart)
                    try:
                        fig.canvas.draw()
                        self.assertEqual(len(ax.lines), count)
                        for index, item in enumerate(panel["data"]["series"]):
                            line = ax.lines[index]
                            self.assertEqual(line.get_label(), item["name"])
                            np.testing.assert_array_equal(line.get_xdata(), panel["data"]["x"])
                            np.testing.assert_array_equal(line.get_ydata(), item["values"])
                    finally:
                        PLOT.plt.close(fig)

    def test_final_svg_includes_all_labels_and_tracks_the_last_series(self) -> None:
        panel = curves(11, "threshold_curve")
        self.save({"template": "asymmetric_hero", "panels": [panel]})
        PLOT.export(self.args)
        manifest = self.root / "result.evidence.json"
        EVIDENCE.check_evidence(manifest, RENDERER)
        svg = ET.parse(self.root / "result.svg")
        labels = [node.text for node in svg.iter("{http://www.w3.org/2000/svg}text")]
        for item in panel["data"]["series"]:
            self.assertEqual(labels.count(item["name"]), 1)
        self.assertTrue((self.root / "result.png").read_bytes().startswith(b"\x89PNG"))
        panel["data"]["series"][-1]["values"][-1] += 1
        (self.root / "frozen.json").write_text(json.dumps([panel]), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "STALE"):
            EVIDENCE.check_evidence(manifest, RENDERER)

    def test_dense_legends_stay_outside_all_panels(self) -> None:
        chart = {"template": "multi_panel", "panels": [curves(9), curves(11), curves(17), curves(8)]}
        fig, axes = PLOT.render_multi_panel(chart)
        try:
            fig.canvas.draw()
            self.assertEqual(len(fig.legends), len(axes))
            boxes = [legend.get_window_extent() for legend in fig.legends]
            for index, box in enumerate(boxes):
                self.assertFalse(any(box.overlaps(ax.bbox) for ax in axes))
                self.assertFalse(any(box.overlaps(other) for other in boxes[:index]))
        finally:
            PLOT.plt.close(fig)

    def test_long_sorted_forest_and_compact_bar_keep_every_row_and_interval(self) -> None:
        labels = [f"row-{j}" for j in range(11)]
        values = np.arange(1, 12)
        forest = {
            "template": "forest",
            "style": {"sort": "desc"},
            "data": {
                "labels": labels,
                "estimates": values.tolist(),
                "ci_low": (values - 0.5).tolist(),
                "ci_high": (values + 0.5).tolist(),
            },
        }
        fig, (ax,) = PLOT.render_forest(forest)
        try:
            self.assertEqual([item.get_text() for item in ax.get_yticklabels()], labels[::-1])
            for index, value in enumerate(values[::-1]):
                np.testing.assert_array_equal(ax.lines[index * 2].get_xdata(), [value - 0.5, value + 0.5])
                np.testing.assert_array_equal(ax.lines[index * 2 + 1].get_xdata(), [value])
        finally:
            PLOT.plt.close(fig)
        bar = {
            "template": "grouped_bar",
            "data": {
                "categories": labels,
                "series": [{"name": "row", "values": values.tolist(), "errors": [0.5] * len(values)}],
            },
        }
        fig, (ax,) = PLOT.render_multi_panel({"template": "multi_panel", "panels": [bar]})
        try:
            np.testing.assert_array_equal([item.get_height() for item in ax.patches], values)
            self.assertEqual(len(ax.collections[0].get_segments()), len(values))
        finally:
            PLOT.plt.close(fig)

    def test_repeated_runs_and_selected_threshold_survive_panel_rendering(self) -> None:
        panel = curves(9, "threshold_curve")
        panel["data"]["series"][-1]["values"] = [[9, 10, 11], [11, 12, 13]]
        panel["data"]["best"] = {"x": 0.7, "y": 12, "label": "selected"}
        for chart in (panel, {"template": "asymmetric_hero", "panels": [panel]}):
            with self.subTest(template=chart["template"]):
                fig, (ax,) = PLOT.RENDERERS[chart["template"]](chart)
                try:
                    self.assertEqual(len(ax.lines), 9)
                    np.testing.assert_array_equal(ax.lines[-1].get_ydata(), [10, 11, 12])
                    self.assertEqual(len(ax.collections), 2)
                    np.testing.assert_array_equal(ax.collections[-1].get_offsets(), [[0.7, 12]])
                finally:
                    PLOT.plt.close(fig)

    def test_a_renderer_regression_blocks_publication_before_replacing_a_previous_file(self) -> None:
        self.save({"template": "multi_panel", "panels": [curves(9)]})
        target = self.root / "result.svg"
        target.write_bytes(b"previous export")

        def incomplete(chart):
            fig, axes = PLOT.render_multi_panel(chart)
            axes[0].lines[-1].remove()
            return fig, axes

        with patch.dict(PLOT.RENDERERS, multi_panel=incomplete), self.assertRaisesRegex(ValueError, "series"):
            PLOT.export(self.args)
        self.assertEqual(target.read_bytes(), b"previous export")
        self.assertFalse((self.root / "result.evidence.json").exists())

    def test_final_rejects_misaligned_rows_broadcasts_and_unsupported_series(self) -> None:
        short = curves(9)
        short["data"]["series"][-1]["values"] = [1, 2]
        bad_runs = curves(9, "threshold_curve")
        bad_runs["data"]["series"][-1]["values"] = [[1, 2], [3, 4], [5, 6]]
        forest = {"labels": ["A", "B"], "estimates": [1, 2], "ci_low": [0, 1], "ci_high": [2, 3]}
        bar = {"template": "grouped_bar", "data": {"categories": ["A", "B"], "series": [{"name": "a", "values": [1]}]}}
        hidden = curves(9)
        hidden["data"]["series"][-1]["name"] = "_unlabelled"
        ignored = curves(9)
        ignored["data"]["series"][-1]["errors"] = [0.1, 0.2, 0.3]
        for chart in (
            hidden,
            ignored,
            {"template": "multi_panel", "panels": [short]},
            {"template": "asymmetric_hero", "panels": [bad_runs]},
            {"template": "forest", "data": {**forest, "ci_high": [2, 3, 4]}},
            {"template": "forest", "data": {**forest, "labels": ["A", "B", "C"]}, "style": {"sort": "desc"}},
            {"template": "asymmetric_hero", "panels": [{"template": "forest", "data": {**forest, "ci_low": [0]}}]},
            bar,
            {"template": "multi_panel", "panels": [bar]},
            {"template": "log_bar", "data": {"categories": ["A", "B"], "values": [5]}},
            {"template": "ablation_barh", "data": {"labels": ["A", "B"], "values": [5]}},
            {"template": "scatter", "data": {"x": [0], "y": [1], "series": [{"name": "lost", "values": [3]}]}},
        ):
            with self.subTest(chart=chart):
                self.save(chart)
                with self.assertRaisesRegex(ValueError, "final evidence check failed"):
                    PLOT.export(self.args)
                self.assertFalse((self.root / "result.svg").exists())
                self.assertFalse((self.root / "result.evidence.json").exists())
