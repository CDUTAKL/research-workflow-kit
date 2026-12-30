"""The installed orchestrator must inspect the selected project without running it."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class ProjectPreflight(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "skills" / "research-workflow-orchestrator"
        self.project = self.root / "论文 项目"
        self.script = self.source / "scripts/project_preflight.py"
        self.script.parent.mkdir(parents=True)
        shutil.copyfile(Path(__file__).resolve().parents[1] / self.script.relative_to(self.root), self.script)
        (self.source / "SKILL.md").write_text("scripts/project_preflight.py scripts/local_check.py", encoding="utf-8")
        other = self.source.parent / "research-final-audit"
        (other / "scripts").mkdir(parents=True)
        (other / "SKILL.md").write_text("scripts/audit_freshness.py", encoding="utf-8")
        (other / "scripts/audit_freshness.py").write_text("raise SystemExit(99)", encoding="utf-8")

    def check(self, code, *args):
        command = [sys.executable, "-ISB", str(self.script), "--project", str(self.project), "--json", *args]
        run = subprocess.run(command, cwd=self.root, text=True, capture_output=True)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return json.loads(run.stdout)

    def test_missing_project_is_read_only_and_shows_bundled_fallbacks(self):
        report = self.check(1)
        self.assertFalse(self.project.exists())
        self.assertEqual(report["missing"], ["scripts/audit_freshness.py", "scripts/local_check.py"])
        self.assertIn("research-final-audit/scripts/audit_freshness.py", report["standalone"])
        self.assertIn("research-workflow-orchestrator/scripts/project_preflight.py", report["standalone"])
        self.assertFalse(report["scripts_ready"])

    def test_scripts_not_executed_and_missing_runtime_is_separate(self):
        (self.project / "scripts").mkdir(parents=True)
        for name in ("local_check.py", "audit_freshness.py"):
            (self.project / "scripts" / name).write_text("raise SystemExit(99)", encoding="utf-8")
        report = self.check(0)
        self.assertTrue(report["scripts_ready"])
        self.assertIn("numpy", report["missing_packages"])
        self.check(1, "--require-runtime")

    def test_missing_skill_inventory_does_not_vacuously_pass(self):
        for path in self.source.parent.glob("*/SKILL.md"):
            path.unlink()
        self.assertIn("error", self.check(2))
