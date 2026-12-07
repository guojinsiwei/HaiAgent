import json
from pathlib import Path
import tempfile
import unittest
from rolling_handover import preboot_boundary


class BoundaryTests(unittest.TestCase):
    def fixture(self,p):
        train=p/'train';train.mkdir()
        (train/'status.json').write_text(json.dumps({'status':'running','results':[{'task_id':'one','status':'agent_done'}]}))
        pending=train/'task-0002';(pending/'model').mkdir(parents=True)
        (pending/'model/run-config.json').write_text('{}')
        return pending,[{'task_id':'one'},{'task_id':'two'}]
    def test_preboot_is_recognized(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);case,tasks=self.fixture(p)
            self.assertEqual(preboot_boundary(p,tasks)[0],1)
    def test_any_request_frame_or_episode_blocks_handover(self):
        for name in ['model/model-responses.jsonl','model/cost-ledger.jsonl','frame.png']:
            with tempfile.TemporaryDirectory() as d:
                p=Path(d);case,tasks=self.fixture(p);(case/name).write_text('evidence')
                self.assertIsNone(preboot_boundary(p,tasks))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);case,tasks=self.fixture(p);(case/'episode').mkdir()
            self.assertIsNone(preboot_boundary(p,tasks))
    def test_result_order_mismatch_is_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);case,tasks=self.fixture(p);tasks[0]['task_id']='other'
            with self.assertRaises(RuntimeError):preboot_boundary(p,tasks)


if __name__=='__main__':unittest.main()
