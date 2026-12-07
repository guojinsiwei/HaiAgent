import copy
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

import replay

TEST_ROOT = Path(__file__).resolve().parent / '.test-tmp'
TEST_ROOT.mkdir(exist_ok=True)


class ReplayTests(unittest.TestCase):
    def rows(self):
        return [dict(index=i, task_id=f'task{i}', domain=str(i % 3), sha256=f'h{i}',
            path=f'/inputs/{i}', same_parent=True, official_score=int(i % 4 == 0),
            evidence_score=i % 7, monitor_counts={'uncertain': int(i % 4 == 0),
            'ineffective': i % 3, 'stalled': 0}) for i in range(1, 100)]

    def test_selects_audited_failure_domains_and_success_controls(self):
        selected = replay.choose_sources(self.rows(), 'without_local')
        self.assertEqual(len(selected), 8)
        self.assertIn(85, [r['index'] for r in selected])
        self.assertEqual({r['domain'] for r in selected}, {'0', '1', '2'})
        self.assertGreaterEqual(sum(r['official_score'] == 1 for r in selected), 2)
        self.assertEqual(len({r['task_id'] for r in selected}), 8)

    def test_excludes_audited_example_if_its_parent_is_stale(self):
        rows = self.rows()
        rows[84]['same_parent'] = False
        selected = replay.choose_sources(rows, 'without_local')
        self.assertNotIn(85, [r['index'] for r in selected])
        self.assertTrue(all(r['same_parent'] for r in selected))

    def test_rejects_insufficient_current_parent_without_relabeling(self):
        with self.assertRaisesRegex(ValueError, 'insufficient'):
            replay.choose_sources(self.rows()[:7], 'full')

    def test_freezes_scored_training_bytes_and_rejects_holdout(self):
        with tempfile.TemporaryDirectory(dir=TEST_ROOT) as directory:
            root = Path(directory)
            arm = root / 'arms' / 'full'
            parent = {'version_id': 'unchanged'}
            source = arm / 'episodes' / '001' / 'batch-source.json'
            snap = {'taskId': 'train', 'halted': 'done', 'collaborationEvolution': parent,
                    'events': [{'type': 'halt', 'reason': 'done'}]}
            replay.save(source, snap)
            replay.save(arm / 'status.json', {'results': [{'index': 1, 'official_score': 1}]})
            manifest = {'tasks': [{'id': 'train', 'domain': 'form', 'split': 'train'}]}
            rows = replay.freeze_scored(root, 'full', manifest, parent, root / 'frozen')
            self.assertEqual(Path(rows[0]['path']).read_bytes(), source.read_bytes())
            self.assertTrue(rows[0]['same_parent'])
            manifest['tasks'][0]['split'] = 'validation'
            with self.assertRaisesRegex(ValueError, 'declared training'):
                replay.freeze_scored(root, 'full', manifest, parent, root / 'frozen2')

    def test_copy_registry_preserves_live_store_and_verified_artifacts(self):
        with tempfile.TemporaryDirectory(dir=TEST_ROOT) as directory:
            root = Path(directory)
            original = root / 'online'
            raw_source = b'{"test":"real bytes"}\n'
            sha = replay.digest(raw_source)
            (original / 'sources').mkdir(parents=True)
            (original / 'sources' / (sha + '.json')).write_bytes(raw_source)
            state = {'runtime_sha256': 'old', 'active': 'v1', 'sources': {
                sha: {'path': 'sources/' + sha + '.json'}}, 'proposals': {}}
            replay.save(original / 'experience-store.json', state)
            before = (original / 'experience-store.json').read_bytes()
            report = replay.copy_registry(original, root / 'review' / 'registry', 'new')
            self.assertEqual(before, (original / 'experience-store.json').read_bytes())
            copied = replay.read(root / 'review' / 'registry' / 'experience-store.json')
            expected = dict(state, runtime_sha256='new')
            self.assertEqual(copied, expected)
            self.assertEqual(report['original_registry_sha256'], replay.digest(before))
            self.assertEqual((root / 'review' / 'registry' / 'sources' / (sha + '.json')).read_bytes(), raw_source)

    def test_registry_artifacts_cannot_escape_copy(self):
        with tempfile.TemporaryDirectory(dir=TEST_ROOT) as directory:
            root = Path(directory)
            original = root / 'online'
            replay.save(original / 'experience-store.json', {'runtime_sha256': 'old', 'active': 'v1',
                'sources': {'s': {'path': '../secret'}}, 'proposals': {}})
            with self.assertRaisesRegex(ValueError, 'confined'):
                replay.copy_registry(original, root / 'review' / 'registry', 'new')

    def test_accounting_reads_existing_1000_limit_without_modifying_calls(self):
        with tempfile.TemporaryDirectory(dir=TEST_ROOT) as directory:
            path = Path(directory) / 'budget.sqlite'
            with closing(sqlite3.connect(path)) as db:
                db.executescript('CREATE TABLE limits(name TEXT, amount REAL);'
                    'CREATE TABLE calls(status TEXT, charge REAL);'
                    "INSERT INTO limits VALUES ('total',1000),('bucket:ablation',1000);"
                    "INSERT INTO calls VALUES ('reserved',207),('settled',92);")
            cfg = dict(path=str(path), bucket='ablation', total_limit_cny=1000, bucket_limit_cny=1000)
            self.assertEqual(replay.accounting(cfg), [('reserved', 1, 207.0), ('settled', 1, 92.0)])
            with closing(sqlite3.connect(path)) as db:
                db.execute("UPDATE limits SET amount=300 WHERE name='total'")
                db.commit()
            with self.assertRaisesRegex(ValueError, 'ceiling differs'):
                replay.accounting(cfg)

    def test_graph_diff_distinguishes_inherited_graph(self):
        graph = {'entry': 'a', 'nodes': [{'id': 'a', 'next': 'b'}, {'id': 'b'}]}
        self.assertFalse(replay.graph_diff(graph, copy.deepcopy(graph))['changed'])
        changed = copy.deepcopy(graph)
        changed['nodes'][0]['next'] = 'c'
        changed['nodes'].append({'id': 'c', 'next': 'b'})
        diff = replay.graph_diff(graph, changed)
        self.assertEqual(diff['added'], ['c'])
        self.assertEqual(diff['modified'], ['a'])


if __name__ == '__main__':
    unittest.main()
