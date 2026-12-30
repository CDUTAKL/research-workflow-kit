"""Installation tests use a completely separate synthetic CODEX_HOME."""

from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import install_skills as installer


class SkillInstallTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name)
        self.root = self.parent / "repository"
        self.source = self.root / "skills"
        self.target = self.parent / "home" / "skills"
        self.draw = installer.DRAW
        self.names = [*self.draw, "research-demo"]
        for name in self.names:
            self.write(self.source, name, "2.10.0")
        self.lock()
        self.output = io.StringIO()
        for ctx in (redirect_stdout(self.output), redirect_stderr(self.output)):
            ctx.__enter__()
            self.addCleanup(ctx.__exit__, None, None, None)

    @staticmethod
    def write(root, name, version):
        path = root / name
        (path / "evals").mkdir(parents=True, exist_ok=True)
        (path / "SKILL.md").write_text(f'---\nname: {name}\nversion: "{version}"\n---\n', encoding="utf-8")
        (path / "evals" / "evals.json").write_text(json.dumps({"version": version}), encoding="utf-8")

    def lock(self, previous=None):
        data = {"schema": 1, "skills": installer.inventory(self.source), "previous": previous or {}}
        (self.root / installer.LOCK).write_text(json.dumps(data), encoding="utf-8")

    def previous(self):
        for name in self.names:
            self.write(self.target, name, "2.9.1")
        self.lock({n: [installer.fingerprint(installer.files(self.target / n))] for n in self.names})

    def cli(self, *args):
        with (
            patch.object(installer, "__file__", str(self.root / "install_skills.py")),
            patch.dict(os.environ, {"CODEX_HOME": str(self.target.parent)}),
        ):
            return installer.main(list(args))

    def test_dry_run_check_and_idempotent_install(self):
        self.assertEqual(self.cli("--dry-run"), 0)
        self.assertEqual(self.cli("--check"), 1)
        self.assertFalse(self.target.parent.exists())
        self.assertEqual(self.cli(), 0)
        self.assertEqual(self.cli("--check"), 0)
        with patch.object(os, "replace", side_effect=AssertionError("unexpected write")):
            self.assertEqual(self.cli("--overwrite"), 0)

    def test_newer_overlay_blocks_every_write_even_with_overwrite(self):
        self.previous()
        self.write(self.target, self.draw[1], "2.11.0")
        snapshot = installer.files(self.target)
        self.assertEqual(self.cli("--overwrite"), 2)
        self.assertEqual(snapshot, installer.files(self.target))
        self.assertEqual(self.cli("--research-only", "--overwrite"), 0)
        self.assertEqual(installer.version(self.target / self.draw[1]), "2.11.0")
        self.assertEqual(installer.version(self.target / self.draw[0]), "2.9.1")
        self.assertEqual(self.cli("--research-only", "--check"), 0)

    def test_no_silent_pair_split_or_downgrade(self):
        self.write(self.target, "drawio", "99.0.0")
        for flags in ([], ["--overwrite"], ["--dry-run"]):
            self.assertEqual(self.cli(*flags), 2)
        self.assertFalse((self.target / self.draw[1]).exists())
        self.assertFalse((self.target / "research-demo").exists())

    def test_local_same_version_edit_and_unversioned_copy_are_protected(self):
        self.assertEqual(self.cli(), 0)
        path = self.target / "drawio" / "SKILL.md"
        for data in (path.read_bytes() + b"local change", b"---\nname: drawio\n---\n"):
            path.write_bytes(data)
            self.assertEqual(self.cli("--overwrite"), 2)
            self.assertEqual(path.read_bytes(), data)

    def test_preserve_extra_files_and_flag_drift(self):
        self.assertEqual(self.cli(), 0)
        local = self.target / "research-demo" / "custom.py"
        local.write_text("custom", encoding="utf-8")
        self.assertEqual(self.cli("--overwrite"), 0)
        self.assertEqual(self.cli("--check"), 1)
        self.assertEqual(local.read_text(encoding="utf-8"), "custom")
        self.assertIn("extra files", self.output.getvalue())

    def test_backup_is_outside_discovery_and_keeps_previous_files(self):
        self.previous()
        before = installer.files(self.target)
        self.assertEqual(self.cli("--overwrite"), 0)
        self.assertEqual(self.cli("--check"), 0)
        (saved,) = self.target.parent.glob("rwk-backup-*")
        self.assertEqual(installer.files(saved), before)
        self.assertEqual(len(list(self.target.rglob("SKILL.md"))), 3)

    def test_second_directory_failure_rolls_back_the_whole_upgrade(self):
        self.previous()
        before = installer.files(self.target)
        original = os.replace

        def simulate_failure(src, dst):
            if Path(src).parent.name.startswith(".rwk-stage-") and Path(dst).name == self.draw[1]:
                raise OSError("simulated write failure")
            return original(src, dst)

        with patch.object(os, "replace", side_effect=simulate_failure):
            self.assertEqual(self.cli("--overwrite"), 2)
        self.assertEqual(before, installer.files(self.target))

    def test_destination_edited_after_plan_is_preserved(self):
        self.previous()
        plan = installer.plan(self.root, self.target, True)
        local = self.target / "research-demo" / "late.py"
        local.write_text("new", encoding="utf-8")
        before = installer.files(self.target)
        with self.assertRaisesRegex(ValueError, "destination changed"):
            installer.apply(self.root, self.target, plan)
        self.assertEqual(before, installer.files(self.target))

    def test_failed_upgrade_recovers_edits_to_already_swapped_tree(self):
        self.previous()
        before = installer.files(self.target)
        original = os.replace

        def edit_then_fail(src, dst):
            if Path(src).parent.name.startswith(".rwk-stage-") and Path(dst).name == self.draw[1]:
                # A live editor may save to the replacement while a sibling is being installed.
                (self.target / self.draw[0] / "late.md").write_bytes(b"edited while installing")
                raise OSError("second swap failed")
            return original(src, dst)

        with patch.object(os, "replace", side_effect=edit_then_fail):
            self.assertEqual(self.cli("--overwrite"), 2)
        self.assertEqual(before, installer.files(self.target))
        copies = list(self.target.parent.glob("rwk-recovery-*/drawio/late.md"))
        self.assertEqual(len(copies), 1)
        self.assertEqual(copies[0].read_bytes(), b"edited while installing")
        self.assertIn(str(copies[0].parents[1]), self.output.getvalue())

    def test_failed_first_install_preserves_runtime_files_and_restores_absence(self):
        original = installer.check_snapshot

        def late_edit(prepared, updated=()):
            if updated:
                cache = self.target / self.draw[0] / "node_modules"
                cache.mkdir()
                (cache / "local").write_bytes(b"retained")
                raise ValueError("late failure")
            return original(prepared, updated)

        with patch.object(installer, "check_snapshot", side_effect=late_edit):
            self.assertEqual(self.cli(), 2)
        self.assertEqual(list(self.target.iterdir()), [])
        copies = list(self.target.parent.glob("rwk-recovery-*/drawio/node_modules/local"))
        self.assertEqual([p.read_bytes() for p in copies], [b"retained"])

    def test_changed_source_mixed_versions_bad_evals_and_overlap_fail_closed(self):
        self.assertEqual(self.cli("--skills-dir", str(self.source)), 2)
        self.write(self.source, "drawio", "2.8.1")
        self.assertEqual(self.cli(), 2)
        self.write(self.source, self.draw[1], "2.8.1")
        self.assertEqual(self.cli(), 2)
        (self.source / "drawio" / "evals" / "evals.json").write_text("{}", encoding="utf-8")
        self.assertEqual(self.cli(), 2)
        self.assertFalse(self.target.exists())

    def test_project_scripts_are_checked_against_the_requested_project(self):
        (self.source / "research-demo" / "SKILL.md").write_text(
            "---\nname: research-demo\n---\nrun scripts/test.py", encoding="utf-8"
        )
        self.lock()
        project = self.parent / "论文 目录"
        self.assertEqual(self.cli("--project", str(project)), 1)
        self.assertFalse(self.target.exists())
        (project / "scripts").mkdir(parents=True)
        (project / "scripts/test.py").touch()
        self.assertEqual(self.cli("--project", str(project)), 0)

    def test_symlinks_cannot_redirect_updates(self):
        self.previous()
        dst = self.target / "drawio"
        other = self.parent / "outside"
        shutil.move(dst, other)
        try:
            dst.symlink_to(other, target_is_directory=True)
        except OSError:
            self.skipTest("host does not permit directory links")
        self.assertEqual(self.cli("--overwrite"), 2)
        self.assertEqual(installer.version(other), "2.9.1")
        dst.unlink()
        shutil.move(other, dst)
        (dst / "shortcut").symlink_to(self.source / "drawio" / "SKILL.md")
        self.assertEqual(self.cli("--overwrite"), 2)

    def test_lock_switch_and_untouched_sibling_cannot_change_mid_transaction(self):
        self.previous()
        plan = installer.plan(self.root, self.target, True)
        before = installer.files(self.target)
        for name in self.draw:
            self.write(self.source, name, "2.8.0")
        self.lock()
        with self.assertRaisesRegex(ValueError, "source lock changed"):
            installer.apply(self.root, self.target, plan)
        self.assertEqual(before, installer.files(self.target))
        for name in self.draw:
            self.write(self.source, name, "2.10.0")
        self.previous()
        self.write(self.target, "drawio", "2.10.0")
        plan = installer.plan(self.root, self.target, True)
        self.write(self.target, "drawio", "3.0.0")
        with self.assertRaisesRegex(ValueError, "destination changed"):
            installer.apply(self.root, self.target, plan)
        self.assertEqual(installer.version(self.target / self.draw[1]), "2.9.1")

    def test_mixed_versions_and_duplicate_entry_points_are_not_silently_accepted(self):
        self.previous()
        self.write(self.target, "drawio", "2.10.0")
        self.assertEqual(self.cli(), 2)
        self.assertEqual(self.cli("--overwrite"), 0)
        for path in (self.target / "drawio-old", self.target / "drawio" / "legacy"):
            shutil.copytree(self.source / "drawio", path)
            self.assertEqual(self.cli("--check"), 2)
            self.assertEqual(self.cli("--overwrite"), 2)
            self.assertTrue((path / "SKILL.md").is_file())
            shutil.rmtree(path)
        shutil.copytree(self.source / "research-demo", self.source / "research-demo-old")
        with self.assertRaisesRegex(ValueError, "declared name"):
            self.lock()

    def test_rollback_failure_preserves_backup_and_restores_other_items(self):
        self.previous()
        original = os.replace
        last = self.target / "research-demo"

        def fail_when_locked(src, dst):
            if Path(dst) == last:
                raise PermissionError("busy")
            return original(src, dst)

        with patch.object(os, "replace", side_effect=fail_when_locked):
            self.assertEqual(self.cli("--overwrite"), 2)
        self.assertIn("rollback incomplete", self.output.getvalue())
        self.assertTrue(list(self.target.parent.glob("rwk-backup-*/research-demo/SKILL.md")))
        for name in self.draw:
            self.assertEqual(installer.version(self.target / name), "2.9.1")

    def test_embedded_checkout_is_not_relocated(self):
        self.previous()
        checkout = self.target / "research-demo" / ".git"
        checkout.mkdir()
        self.assertEqual(self.cli("--overwrite"), 2)
        self.assertTrue(checkout.is_dir())

    def test_vendor_refresh_rejects_unreviewed_residue_and_modified_files(self):
        import subprocess

        from tools.refresh_skill_lock import compare_drawing

        repo = self.parent / "vendor"
        shutil.copytree(self.source, repo / "skills")

        def git(*args):
            return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

        git("init", "-q")
        # The vendoring check compares raw bytes. Keep this disposable Git fixture
        # independent of the Windows runner's default checkout conversion.
        git("config", "core.autocrlf", "false")
        git("add", "skills")
        git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "fixture",
        )
        sha = git("rev-parse", "HEAD")
        compare_drawing(self.root, repo, sha)
        residue = self.source / "drawio" / "retired.py"
        residue.write_bytes(b"obsolete")
        with self.assertRaisesRegex(ValueError, "unreviewed drawing file"):
            compare_drawing(self.root, repo, sha)
        residue.unlink()
        self.write(self.source, "drawio", "3.1.0")
        with self.assertRaisesRegex(ValueError, "upstream mismatch"):
            compare_drawing(self.root, repo, sha)


if __name__ == "__main__":
    unittest.main()
