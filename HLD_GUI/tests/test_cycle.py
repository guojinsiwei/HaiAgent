import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


class CycleTests(unittest.TestCase):
    def test_distinct_contexts_select_distinct_paradigms_and_priority_resolves_overlap(self):
        from hld_gui import Bundle, Episode, Paradigm, Step
        from test_runtime_edges import Host
        bundle = Bundle((
            Paradigm('conflict', 'step', (Step('monitor'), Step('planner'), Step('solver')),
                     {'evidence_conflict': True}, 10),
            Paradigm('blocked', 'step', (Step('monitor'), Step('solver')),
                     {'route_blocked': True}, 20),
        ))
        for signals, selected, roles in [
            ({'evidence_conflict': True}, 'conflict', ('monitor', 'planner', 'solver')),
            ({'route_blocked': True}, 'blocked', ('monitor', 'solver')),
            ({'evidence_conflict': True, 'route_blocked': True}, 'blocked', ('monitor', 'solver')),
            ({}, 'baseline:step', ('monitor', 'solver')),
        ]:
            with self.subTest(signals=signals):
                host = Host()
                episode = Episode(host, bundle)
                episode.dispatch('start')
                host.signals = signals
                segment = episode.dispatch('step')
                self.assertEqual((segment.paradigm, segment.roles), (selected, roles))

    def test_actual_host_learning_registry_runtime_chain(self):
        path = Path(__file__).resolve().parents[1]/'examples/offline_cycle.py'
        spec = importlib.util.spec_from_file_location('offline_cycle', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with TemporaryDirectory() as root:
            report = module.main(root)
            self.assertTrue(report['approved'])
            self.assertTrue(report['old_episode_pinned'])
            self.assertEqual(report['selected_roles'], ['monitor','planner','solver'])
            self.assertTrue(report['accepted'])


if __name__ == '__main__':
    unittest.main()
