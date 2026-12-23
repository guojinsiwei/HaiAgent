"""Offline checks for dispatch through the real mini bridge. Never contacts the provider."""
import tempfile, unittest
from unittest.mock import patch
from pathlib import Path
import ft_run as run
import ft_common as common
import solver
from test_delta_solve import Sandbox, SUBMIT

class FourArm(unittest.TestCase):
    def test_policy(self):
        self.assertEqual([run.temperature('linear',i) for i in range(12)],
                         [1.2,1.11,1.02,.93,.84,.75,.66,.57,.48,.39,.30,.30])
        for a,t in [('fixed',.3),('high',1.),('delta',.3)]:
            self.assertEqual({run.temperature(a,i)for i in range(250)},{t})

    def test_controller(self):
        def fake(folder,meta,cfg,msg,deadline):
            prompt=msg['messages']
            self.assertEqual(cfg,run.CFG)
            arm,i=meta['arm'],meta['step']
            self.assertEqual(meta['temperature'],run.temperature(arm,i))
            assert 'Delta structured' not in prompt[0]['content']
            assert meta['trial'].startswith('full/')
            response='CHECK: test\n'+chr(96)*3+'bash\n'+('ls' if i<10 else SUBMIT)+'\n'+chr(96)*3
            return dict(content=response),dict(charge=.1,body_sha='x')
        with tempfile.TemporaryDirectory() as tmp,patch.object(common,'B',Path(tmp)),patch.object(common,'held',return_value=False),patch.object(common.deep,'call',fake),patch.multiple(solver,temperature=run.temperature,Client=run.Client,World=Sandbox):
            item=dict(task='fixture',role='target',goal='Fix it.',image_id='test',commit='mock')
            for a in ('fixed','high','linear'):
                record=solver.run(item,a,'',Path(tmp)/'full'/a/'fixture'/'attempt-01',dict(id='test',config=run.CFG))
                self.assertEqual(record['status'],'Submitted')
                self.assertEqual(record['turns'],11)
                self.assertAlmostEqual(record['cost_estimate'],1.1)

    def test_no_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(run,'F',Path(tmp)):
            run.save(Path(tmp)/'fixed'/'abc'/'attempt-01'/'official.json',dict(score=0))
            self.assertIsNone(run.full({},['fixed','abc']))

if __name__=='__main__':unittest.main()
