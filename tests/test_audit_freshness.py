import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import audit_freshness as audit


class FreshnessTests(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.root = Path(box.name).resolve()
        self.input = self.root / "论文 修订版.csv"
        self.input.write_text("id,pred\n1,0.92\n", encoding="utf-8")
        self.store = self.root / audit.STORE_RELATIVE

    def cli(self, action, *params, expected=0):
        result = subprocess.run(
            [sys.executable, audit.__file__, "--project", str(self.root), action, "--audit-key", "A.1", *params],
            text=True,
            capture_output=True,
            encoding="utf-8",
        )
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout

    def record(self, result="pass", *inputs, expected=0):
        return self.cli(
            "record",
            "--tier",
            "final",
            "--result",
            result,
            "--files",
            *(inputs or [self.input.name]),
            expected=expected,
        )

    def test_exact_bytes_and_latest_record_are_required(self):
        self.assertIn("No freshness", self.cli("check", expected=1))
        self.record("pass", self.input.name, self.input.name)
        entry = json.loads(self.store.read_text(encoding="utf-8"))["audits"][0]
        self.assertEqual(len(entry["inputs"]), 1)
        self.assertIn("FRESH", self.cli("check", "--tier", "final"))
        self.cli("check", "--tier", "quick", expected=1)
        self.input.write_text("id,pred\n1,0.93\n", encoding="utf-8")
        self.assertIn("STALE", self.cli("check", expected=1))
        self.record("pass_with_notes")
        self.cli("check")
        self.input.unlink()
        self.assertIn("STALE", self.cli("check", expected=1))

    def test_non_passing_record_is_never_approval(self):
        self.record()
        self.record("no_go", self.input.name, "absent", ".")
        self.assertIn("not a pass", self.cli("check", expected=2))
        self.record("pass", "absent", expected=2)
        self.record("pass", ".", expected=2)
        self.assertIn("no_go", self.cli("check", expected=2))

    def test_reject_escaped_paths_and_self_reference(self):
        for item in ("../outside.csv", str(self.input), audit.STORE_RELATIVE.as_posix()):
            self.record("pass", item, expected=2)
        self.assertFalse(self.store.exists())

    def test_truncated_or_forged_empty_records_cannot_pass(self):
        self.record()
        data = json.loads(self.store.read_text(encoding="utf-8"))
        entry = data["audits"][0]
        for update in (
            {"inputs": []},
            {"inputs": [{}]},
            {"inputs": [{"path": "x", "state": "missing"}]},
            {"inputs": [{"path": "x", "state": "present", "sha256": "abc"}]},
            {"tier": "typo"},
            {"audit_id": None},
        ):
            data["audits"] = [{**entry, **update}]
            self.store.write_text(json.dumps(data), encoding="utf-8")
            self.cli("check", expected=2)
        self.store.write_text("[]", encoding="utf-8")
        self.cli("check", expected=2)
