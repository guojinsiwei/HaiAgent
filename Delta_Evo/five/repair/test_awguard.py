"""Offline tests for exclusive admission. Run under Python on Linux."""
from contextlib import contextmanager
from pathlib import Path
import json
import tempfile
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from fix_transport import install


class Slots:
    entered=0
    @contextmanager
    def slot(self,folder,lease):
        self.entered+=1
        yield
    def excluded(self,folder):
        return 4.


class Recovery(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(dir='.')
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.audit=self.root/'audit'
        self.audit.mkdir()
        self.clock=10000.
        self.probes=0
        self.guard=self.admission()
        self.other=self.admission()
        (self.root/'job.json').write_text('{"benchmark":"appworld"}')

    def admission(self):
        gate=SimpleNamespace(PEER='192.0.2.1',SLOTS=Slots(),_ingress_probe=self.probe)
        install(gate,self.root/'shared')
        return gate.SLOTS

    def probe(self):
        self.probes+=1
        return 'TLSv1.3',404

    def unavailable(self,lease,status,kind=None):
        with (self.audit/'host-ledger.jsonl').open('a') as f:
            print(json.dumps(dict(event='headers',lease=lease,status=status)),file=f)
            if kind:print(json.dumps(dict(event='terminal',lease=lease,kind=kind)),file=f)

    def delay(self,dt):
        self.clock+=dt

    def test_shared_delay_and_excluded_time(self):
        with patch('fix_transport.time.time',lambda:self.clock),patch('fix_transport.time.monotonic',lambda:self.clock),patch('fix_transport.time.sleep',self.delay):
            with self.guard.slot(self.audit,'a'):
                self.unavailable('a',502)
            with self.other.slot(self.audit,'b'):
                self.assertEqual(self.other.excluded(self.audit),9.)
                self.unavailable('b',200,'response.failed')
            with self.guard.slot(self.audit,'c'):
                self.assertEqual(self.guard.excluded(self.audit),14.)
                self.unavailable('c',200,'response.completed')
            with self.other.slot(self.audit,'d'):
                self.assertEqual(self.other.excluded(self.audit),9.)
            self.assertEqual(self.probes,3)
            self.assertEqual(self.guard.base.entered,2)
            self.assertEqual(self.other.base.entered,2)

    def test_other_benchmark_never_paused(self):
        (self.root/'job.json').write_text('{"benchmark":"tb21"}')
        with self.guard.slot(self.audit,'a'):
            self.unavailable('a',502)
        self.assertEqual(self.probes,0)
        self.assertEqual(self.guard.excluded(self.audit),4.)
        self.assertFalse((self.root/'shared/state.json').exists())

    def test_bad_health_check_does_not_open_model_slot(self):
        with patch('fix_transport.time.time',lambda:self.clock),patch('fix_transport.time.monotonic',lambda:self.clock),patch('fix_transport.time.sleep',self.delay):
            self.guard.gate._ingress_probe=lambda:('TLSv1.3',503)
            with self.assertRaisesRegex(RuntimeError,'health_check_timeout'):
                with self.guard.slot(self.audit,'a'):
                    self.fail('incorrectly admitted')
            self.assertEqual(self.guard.base.entered,0)
            self.assertGreaterEqual(self.guard.excluded(self.audit),129.)


if __name__=='__main__':
    unittest.main()
