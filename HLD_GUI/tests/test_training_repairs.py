from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

from hld_gui import Bundle, Evaluation, Feedback, Usage
from hld_gui.gepa import GEPAProposer
from test_gui_host import ACTIONS, host_module
from test_protected_gepa import fixture_proposer


class TrainingRepairTests(unittest.TestCase):
    def test_actual_failed_triple_click_maps_once_to_native_count(self):
        raw = dict(action_type="TRIPLE_CLICK", x=560, y=270)
        self.assertEqual(host_module.validate_action(raw, ACTIONS, (1280, 720)),
                         dict(action_type="CLICK", num_clicks=3, x=560, y=270))
        self.assertEqual(raw['action_type'], 'TRIPLE_CLICK')
        for bad in ({**raw, 'num_clicks': 2}, {**raw, 'x': 9000}, {**raw, 'extra': True}):
            with self.assertRaises(ValueError):
                host_module.validate_action(bad, ACTIONS, (1280,720))

    def test_full_epoch_real_gepa_covers_all_training_and_selection(self):
        reflected = set()
        def propose(state):
            reflected.update(row['task_id'] for row in state['training'])
            return fixture_proposer(state)
        def evaluate(task, bundle, split):
            return Evaluation(task, bundle.identity, int(bundle.identity != Bundle().identity), Usage(10,2)), {}
        training, selection = [f't{i}' for i in range(8)], ['s0','s1']
        with TemporaryDirectory() as out:
            search = GEPAProposer(propose,evaluate,training_ids=training,selection_ids=selection,
                max_evaluations=32,max_proposals=4,minibatch_size=2,require_full_coverage=True,out=Path(out)/'search')
            result=search(dict(parent=Bundle().to_dict(), training=[dict(task_id=t,trace={}) for t in training+selection]))
        self.assertEqual(reflected,set(training))
        self.assertEqual({t.task_id for t in result.search.trials},set(training+selection))


if __name__=='__main__':
    unittest.main()
