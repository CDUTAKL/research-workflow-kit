import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from scripts.prepare_thesis_review import Preparer, digest, matches, sections


def put(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding='utf-8')
    return path


class ReviewPreparationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cache = self.root / '.cache' / 'review'
        self.base_text = '# 第1章 绪论\n\n原文。\n\n## 1.1 问题\n\n细节。\n'
        self.manuscript = put(self.root / 'current.md', self.base_text)
        self.frozen = put(self.root / 'baseline.md', self.base_text)
        put(self.root / 'rubric.json', json.dumps({'rubric_id': 'R', 'criteria': [{'id': 'BR-01'}]}))
        put(self.root / 'anchors.json', '{"anchors": 1}')
        put(self.root / 'protocol.md', 'protocol')
        put(self.root / 'instructions.md', 'instructions')
        self.evidence = put(self.root / 'evidence.md', 'source-grounded evidence')
        put(self.root / 'input.txt', 'abc')
        self.check_script = put(self.root / 'check.py', "from pathlib import Path\nPath('result.txt').write_text(Path('input.txt').read_text())\n")
        self.scorecard = self.root / 'baseline-scorecard.json'
        card = {
            'rubric_id': 'R', 'protocol_id': 'P', 'anchors_sha256': digest(self.root / 'anchors.json'),
            'packet': {'frozen_manuscript_path': 'baseline.md', 'manuscript_sha256': digest(self.frozen),
                       'evidence': [{'id': 'E', 'sha256': digest(self.evidence), 'reviewed': True}]},
        }
        put(self.scorecard, json.dumps(card))
        self.config = {
            'schema_version': 1, 'protocol_id': 'P', 'review_mode': 'paired_revision',
            'baseline_scorecard': 'baseline-scorecard.json', 'baseline_scorecard_sha256': digest(self.scorecard),
            'manuscript': 'current.md', 'rubric': 'rubric.json', 'anchors': 'anchors.json',
            'protocol': 'protocol.md', 'reviewer_instructions': 'instructions.md',
            'evidence': [{'id': 'E', 'path': 'evidence.md', 'reviewer_safe': True}],
            'baseline_evidence_exclusions': {}, 'sources': [
                {'id': 'S', 'evidence_id': 'E', 'reviewed_sha256': digest(self.evidence),
                 'citations': [12], 'locator': 'p.1', 'reading_status': 'verified_fulltext',
                 'comparison_status': 'compared'}],
            'required_citations': [12], 'evidence_inventory_confirmed': True,
            'evidence_inventory_scope': 'synthetic packet',
            'checks': [{'id': 'C', 'script': 'check.py', 'args': [], 'inputs': ['input.txt'],
                        'outputs': ['result.txt'], 'evidence_ids': ['E'], 'scope': 'copy input to output',
                        'dependency_scope_confirmed': True, 'timeout_seconds': 2}],
            'claims': [{'id': 'CLAIM', 'summary': 'synthetic claim', 'sections': ['第1章'],
                        'evidence_ids': ['E'], 'source_ids': ['S'], 'criteria': ['BR-01'], 'depends_on': []}],
        }
        self.config_path = put(self.root / 'config.json', json.dumps(self.config, ensure_ascii=False))

    def tearDown(self):
        self.tmp.cleanup()

    def preparer(self, run_checks=True, config=None):
        value = dict(config or self.config)
        value['_config_path'] = 'config.json'
        prep = Preparer(self.root, value, self.cache, run_checks=run_checks,
                        cache_secret=b'test-only cache authentication key')
        prep.input('config.json')
        return prep

    def test_exact_repeat_reuses_computation_and_structure(self):
        first = self.preparer()
        report1, _ = first.prepare()
        self.assertTrue(report1['ready_for_dispatch'])
        second = self.preparer()
        report2, _ = second.prepare()
        self.assertEqual(report2['checks'][0]['status'], 'reused_success')
        self.assertEqual(report2['cache_statistics']['check_hits'], 1)
        self.assertGreater(report2['cache_statistics']['structure_hits'], 0)

    def test_same_size_and_mtime_content_change_invalidates(self):
        self.preparer().prepare()
        before = (self.root / 'input.txt').stat()
        put(self.root / 'input.txt', 'xyz')
        os.utime(self.root / 'input.txt', ns=(before.st_atime_ns, before.st_mtime_ns))
        report, _ = self.preparer().prepare()
        self.assertEqual(report['checks'][0]['status'], 'executed_success')

    def test_changed_check_code_invalidates(self):
        self.preparer().prepare()
        put(self.check_script, "from pathlib import Path\nPath('result.txt').write_text('new')\n")
        report, _ = self.preparer().prepare()
        self.assertEqual(report['checks'][0]['status'], 'executed_success')
        self.assertEqual((self.root / 'result.txt').read_text(), 'new')

    def test_changed_check_arguments_invalidate(self):
        self.preparer().prepare()
        config = json.loads(json.dumps(self.config))
        config['checks'][0]['args'] = ['different']
        report, _ = self.preparer(config=config).prepare()
        self.assertEqual(report['checks'][0]['status'], 'executed_success')

    def test_changed_policy_fingerprint_invalidates_check(self):
        self.preparer().prepare()
        put(self.root / 'protocol.md', 'changed protocol')
        report, _ = self.preparer().prepare()
        self.assertEqual(report['checks'][0]['status'], 'executed_success')

    def test_modified_output_invalidates_cache(self):
        self.preparer().prepare()
        put(self.root / 'result.txt', 'tampered')
        report, _ = self.preparer().prepare()
        self.assertEqual(report['checks'][0]['status'], 'executed_success')

    def test_forged_cache_record_cannot_bypass_check_execution(self):
        first, _ = self.preparer().prepare()
        key = first['checks'][0]['cache_key']
        cache_path = self.cache / 'checks' / f'{key}.json'
        record = json.loads(cache_path.read_text())
        put(self.root / 'result.txt', 'forged output')
        record['outputs'] = {'result.txt': digest(self.root / 'result.txt')}
        record['cache_hmac_sha256'] = '0' * 64
        cache_path.write_text(json.dumps(record), encoding='utf-8')
        second, _ = self.preparer().prepare()
        self.assertEqual(second['checks'][0]['status'], 'executed_success')
        self.assertEqual((self.root / 'result.txt').read_text(), 'abc')

    def test_nonzero_check_is_not_cached_as_success(self):
        put(self.check_script, 'raise SystemExit(3)\n')
        failed, _ = self.preparer().prepare()
        self.assertEqual(failed['checks'][0]['status'], 'failed')
        self.assertEqual(list((self.cache / 'checks').glob('*.json')) if (self.cache / 'checks').exists() else [], [])

    def test_timeout_is_not_cached_as_success(self):
        put(self.check_script, 'import time\ntime.sleep(0.2)\n')
        config = dict(self.config)
        config['checks'] = [dict(self.config['checks'][0], timeout_seconds=0.02)]
        failed, _ = self.preparer(config=config).prepare()
        self.assertEqual(failed['checks'][0]['status'], 'failed')

    def test_stale_source_reading_attestation_blocks(self):
        config = json.loads(json.dumps(self.config))
        config['sources'][0]['reviewed_sha256'] = '0' * 64
        report, impact = self.preparer(config=config).prepare()
        self.assertFalse(report['ready_for_dispatch'])
        self.assertIn('CLAIM', [c['id'] for c in impact['claims'] if c['status'] == 'reread_required'])

    def test_section_prefix_respects_numeric_boundary(self):
        records = sections('# 第3章 方法\n\n总述\n\n## 3.1 任务\n\n甲\n\n## 3.10 讨论\n\n乙\n')
        task_key = next(k for k, row in records.items() if row['title'] == '3.1 任务')
        discussion_key = next(k for k, row in records.items() if row['title'] == '3.10 讨论')
        self.assertTrue(matches(task_key, '3.1'))
        self.assertFalse(matches(discussion_key, '3.1'))

    def test_unmapped_changed_section_forces_full_review(self):
        put(self.manuscript, self.base_text + '\n# 附录新增章节\n\n未登记。\n')
        report, impact = self.preparer().prepare()
        self.assertTrue(impact['full_review_fallback'])
        self.assertEqual(impact['affected_criteria'], ['BR-01'])
        self.assertEqual(impact['claims'][0]['status'], 'reread_required')

    def test_registered_change_routes_dependent_claims(self):
        put(self.manuscript, self.base_text.replace('细节。', '修订细节。'))
        config = json.loads(json.dumps(self.config))
        config['claims'].append({'id': 'SUMMARY', 'summary': 'dependent', 'sections': ['第1章'],
                                 'evidence_ids': ['E'], 'source_ids': ['S'], 'criteria': ['BR-01'],
                                 'depends_on': ['CLAIM']})
        report, impact = self.preparer(config=config).prepare()
        self.assertFalse(impact['full_review_fallback'])
        self.assertTrue(all(c['status'] == 'reread_required' for c in impact['claims']))

    def test_scorecard_cannot_be_frozen_as_reviewer_evidence(self):
        config = json.loads(json.dumps(self.config))
        score_evidence = put(self.root / 'other-scorecard.json', json.dumps({'assessment_id': 'A', 'criteria': []}))
        config['evidence'] = [{'id': 'E', 'path': 'other-scorecard.json', 'reviewer_safe': True}]
        config['sources'][0]['reviewed_sha256'] = digest(score_evidence)
        report, _ = self.preparer(config=config).prepare()
        self.assertFalse(report['ready_for_dispatch'])

    def test_baseline_scorecard_cannot_be_used_as_reviewer_instructions(self):
        config = json.loads(json.dumps(self.config))
        config['reviewer_instructions'] = 'baseline-scorecard.json'
        report, _ = self.preparer(config=config).prepare()
        self.assertFalse(report['ready_for_dispatch'])

    def test_path_escape_rejected(self):
        with self.assertRaises(ValueError):
            from scripts.prepare_thesis_review import local
            local(self.root, '../outside.txt')

    def test_input_drift_during_check_is_not_cached(self):
        put(self.check_script, "from pathlib import Path\nPath('input.txt').write_text('changed')\nPath('result.txt').write_text('ok')\n")
        report, _ = self.preparer().prepare()
        self.assertEqual(report['checks'][0]['status'], 'failed')
        self.assertEqual(list((self.cache / 'checks').glob('*.json')) if (self.cache / 'checks').exists() else [], [])

    def test_freeze_manifest_hashes_exact_files_and_excludes_scorecards(self):
        prep = self.preparer()
        report, _ = prep.prepare()
        out = self.root / 'out'
        out.mkdir()
        packet = Path(prep.freeze(out))
        manifest = json.loads((packet / 'manifest.json').read_text())
        for row in manifest['files']:
            self.assertEqual(digest(packet / row['path']), row['sha256'])
        self.assertFalse(any('scorecard' in row['path'] for row in manifest['files']))
        self.assertFalse((packet / 'evidence' / 'BASE.json').exists())


if __name__ == '__main__':
    unittest.main()
