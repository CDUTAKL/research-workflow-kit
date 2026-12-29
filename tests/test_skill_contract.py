import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import audit_skills


class SkillContractTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.skill = self.root / "skills/demo"
        self.skill.mkdir(parents=True)
        self.entry = self.skill / "SKILL.md"

    def run_audit(self, strict=False, expected=0):
        args = [sys.executable, audit_skills.__file__, "--root", str(self.root), "--json"]
        if strict:
            args.append("--strict-style")
        result = subprocess.run(args, text=True, capture_output=True)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return json.loads(result.stdout)["summary"]

    def test_description_style_is_independent_of_missing_metadata(self):
        self.entry.write_text("---\nname: demo\ndescription: Draw a diagram when requested.\n---\n", encoding="utf-8")
        summary = self.run_audit()
        self.assertEqual((summary["metadataIssues"], summary["metadataWarnings"]), (0, 1))
        self.run_audit(strict=True, expected=1)
        self.entry.write_text("---\nname: demo\n---\n", encoding="utf-8")
        self.assertEqual(self.run_audit(expected=1)["metadataIssues"], 1)

    def test_only_declared_reference_root_is_used_and_missing_file_still_fails(self):
        entry = "---\nname: demo\ndescription: Use when a diagram is requested.\n---\n"
        rel = "examples/palettes/README.md"
        file = self.skill / "references" / rel
        file.parent.mkdir(parents=True)
        file.write_text("example", encoding="utf-8")
        self.entry.write_text(entry + rel, encoding="utf-8")
        self.assertEqual(self.run_audit(expected=1)["brokenReferences"], 1)
        self.entry.write_text(entry + "All paths below live under `references/`\n" + rel, encoding="utf-8")
        self.assertEqual(self.run_audit(strict=True)["brokenReferences"], 0)
        file.unlink()
        self.assertEqual(self.run_audit(expected=1)["brokenReferences"], 1)
