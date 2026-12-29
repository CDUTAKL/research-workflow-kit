import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import audit_id_lifecycle, audit_skills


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

    def test_public_catalog_matches_every_installed_skill(self):
        repo = Path(__file__).resolve().parents[1]
        catalog = (repo / "README.md").read_text(encoding="utf-8").split("## Included Skills", 1)[1]
        names = catalog.split("```text", 1)[1].split("```", 1)[0].strip().splitlines()
        managed = json.loads((repo / "skills.lock.json").read_text(encoding="utf-8"))["skills"]
        self.assertCountEqual(names, list(managed))

    def test_checksum_labels_are_not_unmanaged_evidence_ids(self):
        (self.root / "record.md").write_text(
            "SHA-256, SHA-512. EXP-032, ABC-333, TBL-101-summary, SHA-333 and SHA-256-NEW.\n",
            encoding="utf-8",
        )
        counts, _, unknown = audit_id_lifecycle.scan_console_ids(self.root)
        self.assertEqual(counts["EXP-032"], 1)
        self.assertEqual(unknown, {"ABC-333", "TBL-101", "SHA-333", "SHA-256-NEW"})

    def test_doctor_blocks_an_unsupported_final_claim_but_allows_incomplete_drafts(self):
        doctor = Path(audit_skills.__file__).with_name("research_workflow_doctor.py")
        thesis = self.root / "docs" / "thesis"
        thesis.mkdir(parents=True)
        for status, expected in (("draft", 0), ("supported", 1), ("final", 1)):
            (thesis / "claim-evidence-map.md").write_text(
                "| Claim ID | Claim Draft | Status | Experiment Evidence | Figure/Table | "
                "Literature Evidence | Caveat | Next Action |\n"
                "|---|---|---|---|---|---|---|---|\n"
                f"| CLM-001 | example | {status} | TBD | TBD | TBD | none | review |\n",
                encoding="utf-8",
            )
            result = subprocess.run([sys.executable, doctor], cwd=self.root, text=True, capture_output=True)
            self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
            if expected:
                self.assertIn("CLM-001 is marked supported but has no structured evidence ID", result.stdout)
