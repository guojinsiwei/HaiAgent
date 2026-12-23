"""Offline handover tests. Never open a campaign lock or access a model."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
from maintenance import managed as m

class Handover(unittest.TestCase):
    def test_takes_only_clean_state(self):
        s=dict(pid=m.OLDPID,plan=m.PLAN,phase='needs_review',scored=120,failed=20,pending=10,active=[])
        m.final_state(s)
        for change in (dict(phase='running'),dict(phase='paused'),dict(active=[[1]]),dict(pid=0),dict(plan='abc'),
                       dict(error='some issue'),dict(failed=21)):
            with self.assertRaises(Exception):m.final_state(dict(s,**change))

    def test_zero_unknown_and_pairing(self):
        j=['p',0,'high']
        r=dict(plan=m.PLAN,trial='trial',phase='formal',arm='high',branch='q',task='t',event='start',
               uid='u',body_sha='h',physical=1,temperature=1.6,role='solver',requested=m.gate.CFG['model'],
               endpoint=m.gate.client.route.ENDPOINT,thinking='disabled',returned=m.gate.CFG['model'],
               route=dict(peer=m.gate.client.route.PIN,fallback=False))
        t=dict(r,posted=True,http=200,done=True,unknown=False,event='error',charge=.2,tokens=4)
        meter=dict(physical=1,solver=1,spent=.2,tokens=4)
        with patch.object(m.d,'points',{'p':dict(task='t')},create=True):
            def go(seq):return m.validate_closed(seq,meter,j,dict(id='trial'),'q')
            self.assertEqual(go([r,t]),[t])
            for bad in ([r],[t],[r,r,t],[r,t,t],[r,dict(t,unknown=True)],[r,dict(t,done=False)],
                        [r,dict(t,temperature=1.2)],[r,dict(t,body_sha='other')],[r,dict(t,trial='x')],
                        [r,dict(t,charge=.15)],[r,dict(t,route=dict(peer='x',fallback=False))]):
                with self.assertRaises(Exception):go(bad)

    def test_no_third_try_no_rescore(self):
        j=['p',0,'high']
        with TemporaryDirectory() as tmp,patch.object(m.d,'dest',return_value=Path(tmp)),              patch.object(m.d,'plan',dict(id=m.PLAN,cfg=m.gate.CFG),create=True),              patch.dict(m.retry,{tuple(j):dict(hashes={'mark':m.sha(b'x')})}):
            a=Path(tmp)/'attempt-01';a.mkdir()
            (a/'mark').write_bytes(b'x')
            self.assertEqual(m.inspect(j),('new',2))
            for name in ('solved.json','official.json','assessment-error.json'):
                f=a/name
                f.write_bytes(b'{}')
                with self.assertRaises(Exception):m.inspect(j)
                f.unlink()
            b=Path(tmp)/'attempt-02';b.mkdir()
            m.save(b/'job.json',m.job(m.d.plan,j,'formal',2))
            with self.assertRaises(Exception):m.inspect(j)
            m.save(b/'interruption.json',{})
            self.assertEqual(m.inspect(j),('failed',None))
            (b/'workspace.diff').write_bytes(b'patch')
            m.save(b/'official.json',dict(plan=m.PLAN,point='p',repeat=0,arm='high',score=0,patch_sha256=m.sha(b'patch')))
            self.assertEqual(m.inspect(j),('graded',0))
            (a/'mark').write_bytes(b'drift')
            with self.assertRaises(Exception):m.inspect(j)
