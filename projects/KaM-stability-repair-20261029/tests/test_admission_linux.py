import fcntl,json,tempfile,threading,time,unittest
from pathlib import Path
from python.request_gate import request_slot,controller_slot
from scripts.prepare_stability_gates import prepare
from unittest.mock import patch


class AdmissionTests(unittest.TestCase):
    def test_limit_change_between_scan_and_lock_is_rechecked(self):
        with tempfile.TemporaryDirectory() as d:
            cfg=prepare(Path(d)/'gates',model_limit=2);root=Path(cfg['transport_gate_directory'])
            lock=(root/'slot-0.lock').open('r+');fcntl.flock(lock,fcntl.LOCK_EX)
            entered=threading.Event();changed=threading.Event();release=threading.Event();original=fcntl.flock
            def on_lock(file,operation):
                if operation==fcntl.LOCK_EX|fcntl.LOCK_NB and str(getattr(file,'name','')).endswith('slot-1.lock'):
                    temp=root/'settings.tmp';temp.write_text(json.dumps({'max_inflight':1}));temp.replace(root/'settings.json');changed.set()
                return original(file,operation)
            def worker():
                with request_slot(cfg):entered.set();release.wait(5)
            with patch('python.request_gate.fcntl.flock',side_effect=on_lock):
                t=threading.Thread(target=worker);t.start()
                try:
                    self.assertTrue(changed.wait(3));self.assertFalse(entered.wait(.3))
                    original(lock,fcntl.LOCK_UN);self.assertTrue(entered.wait(3))
                finally:
                    lock.close();release.set();t.join(5)
            self.assertFalse(t.is_alive())
    def test_waiter_observes_lowered_limit_without_killing_active_requests(self):
        with tempfile.TemporaryDirectory() as d:
            cfg=prepare(Path(d)/'gates',model_limit=2)
            root=Path(cfg['transport_gate_directory'])
            locks=[(root/f'slot-{i}.lock').open('r+') for i in range(2)]
            for f in locks:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            entered=threading.Event();release=threading.Event()
            def worker():
                with request_slot(cfg):entered.set();release.wait(5)
            t=threading.Thread(target=worker);t.start()
            try:
                self.assertFalse(entered.wait(.2))
                temp=root/'settings.tmp';temp.write_text(json.dumps({'max_inflight':1}));temp.replace(root/'settings.json')
                # Keep slot 0 occupied; slot 1 is now outside the new limit.
                fcntl.flock(locks[1],fcntl.LOCK_UN)
                self.assertFalse(entered.wait(.4))
                fcntl.flock(locks[0],fcntl.LOCK_UN)
                self.assertTrue(entered.wait(2))
            finally:
                for f in locks:f.close()
                release.set();t.join(5)
            self.assertFalse(t.is_alive())

    def test_controller_startup_pool_does_not_consume_model_slot(self):
        with tempfile.TemporaryDirectory() as d:
            cfg=prepare(Path(d)/'gates',model_limit=1,controller_limit=1)
            with request_slot(cfg):
                with controller_slot(cfg):pass
