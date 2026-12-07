import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('zh_switch',Path(__file__).with_name('switch.py'))
switch=importlib.util.module_from_spec(spec);spec.loader.exec_module(switch)

class SwitchTests(unittest.TestCase):
    def test_exact_root_only(self):
        root=Path('/experiment/maintenance/zh')
        for value,expected in [(str(root),True),(str(root)+'-v3',False),('/experiment',False)]:
            p=dict(pid=1,state='S',start='100',argv=[b'python',b'arm',b'--root',value.encode()])
            self.assertEqual(switch.belongs(p,root),expected)
    def test_zombie_never_signalled(self):
        p=dict(pid=1,start='100',state='Z')
        with patch.object(switch,'proc',return_value=p),patch.object(switch.os,'kill') as kill:
            switch.signal_exact(p,15);kill.assert_not_called()
    def test_reused_pid_never_signalled(self):
        with patch.object(switch,'proc',return_value=dict(pid=1,start='200',state='S')),patch.object(switch.os,'kill') as kill:
            switch.signal_exact(dict(pid=1,start='100'),15);kill.assert_not_called()
    def test_matching_identity_only(self):
        with patch.object(switch,'proc',return_value=dict(pid=1,start='100',state='S')),patch.object(switch.os,'kill') as kill:
            switch.signal_exact(dict(pid=1,start='100'),15);kill.assert_called_once_with(1,15)

if __name__=='__main__':unittest.main()
