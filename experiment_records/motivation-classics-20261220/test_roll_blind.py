import json,unittest,tempfile
from pathlib import Path
from roll_blind import cue,classify

class AuditTest(unittest.TestCase):
    def test_cue(self):
        self.assertEqual(cue('test-4970','grep min_lines tests/'),'threshold')
        self.assertEqual(cue('test-4970','grep min-similarity a.py'),'threshold')
        self.assertIsNone(cue('test-4970','pwd'))
    def test_receipts(self):
        with tempfile.TemporaryDirectory()as d:
            def event(i,cmd,out,h):
                return json.dumps(dict(type='tool',index=i,command=cmd,output=out,scope='sha256:'+h,returncode=0))
            path=Path(d)/'events.jsonl'
            s=dict(task='test-4970',patch='a')
            path.write_text(event(0,'grep min_lines x.py','No such file or directory','a')+'\n'+event(1,'pytest','7 passed','a')+'\n')
            r=classify(s,Path(d))
            self.assertEqual(r['unavailable'],1)
            self.assertFalse(r['test_after_change'])
            self.assertIsNone(r['route'])
            with path.open('a') as f:
                print(event(2,'grep min_lines y.py','x=1','a'),event(3,'sed -i a','ok','b'),event(4,'pytest','3 failed','b'),sep='\n',file=f)
            r=classify(s,Path(d))
            self.assertTrue(r['test_after_change'])
            self.assertEqual(r['route'],'threshold')
if __name__=='__main__':unittest.main()
