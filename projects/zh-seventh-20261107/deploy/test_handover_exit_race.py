import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


spec=importlib.util.spec_from_file_location('zh_handover',Path(__file__).with_name('handover_r2.py'))
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class ExitRaceTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.directory.cleanup)
        self.root=Path(self.directory.name)
        self.case=self.root/'arms/full/train/task-0003';self.case.mkdir(parents=True)
        (self.case/'worker.json').write_text(json.dumps({'pid':12345,'coordinator_pid':999}))
        (self.case/'r2-zero-start.json').write_text(json.dumps({'pid':12345,'model_requests':0}))

    def test_empty_cmdline_then_zombie_is_gone(self):
        with patch.object(module,'alive',side_effect=[True,False,False]),patch.object(Path,'read_bytes',return_value=b''):
            self.assertEqual(module.workers(self.root,999),[])

    def test_nonempty_reused_pid_identity_is_rejected(self):
        with patch.object(module,'alive',return_value=True),patch.object(Path,'read_bytes',return_value=b'unrelated\0process\0'):
            with self.assertRaisesRegex(RuntimeError,'identity changed'):module.workers(self.root,999)

    def test_live_correct_worker_remains_parked(self):
        command=b'python\0'+str(self.root).encode()+b'\0'+str(self.case/'execution.json').encode()+b'\0'
        with patch.object(module,'alive',return_value=True),patch.object(Path,'read_bytes',return_value=command):
            result=module.workers(self.root,999)
            self.assertEqual(len(result),1)
            self.assertTrue(result[0]['parked_zero_start'])
            self.assertEqual(result[0]['pid'],12345)


if __name__=='__main__':unittest.main()
