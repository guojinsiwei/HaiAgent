import unittest, itertools, math
from pathlib import Path
from metrics import *
from patches import coverage

# Execute definitions only; no server or historical dataset is needed for these tests.
features={}
exec((HERE/'extract.py').read_text(encoding='utf-8').split('rows=[];sources={}')[0],features)

def record(actions,score):
    return dict(actions=[[s] for s in actions],score=score,bench='SWE')

def block(a,b):
    return {'t':{0:{m:a for m in ARMS},1:{m:b for m in ARMS}}}

class Sanity(unittest.TestCase):
    def test_same_success(self):
        r,_=evaluate(block(record('abc',1),record('cba',1)))
        self.assertEqual((r[0]['D'],r[0]['P2'],r[0]['V']),(0,1,0))
    def test_both_pass(self):
        r,_=evaluate(block(record('abc',1),record('def',1)))
        self.assertEqual((r[0]['V'],r[0]['D'],r[0]['P2']),(1,1,1))
    def test_failed(self):
        r,_=evaluate(block(record('abc',1),record('def',0)))
        self.assertEqual((r[0]['V'],r[0]['D'],r[0]['P2']),(0,1,0))
        self.assertIsNone(r[0]['success_distance'])
    def test_align_window(self):
        b=block(record('abc',1),record('abd',1))
        b['t'][0]['high']=record('ab',1)
        self.assertTrue(all(r['D']==0 for r in evaluate(b)[0]))
    def test_missing(self):
        b=block(record('',1),record('abc',1))
        self.assertFalse(evaluate(b)[0])
    def test_exact_rarefaction(self):
        s=[1,2,2,3,0,0]
        self.assertAlmostEqual(coverage({1:1,2:2,3:1},6,3),mean(len(set(x)-{0}) for x in combinations(s,3)))
    def test_diff(self):
        patch=b'diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -11,2 +11,2 @@\n abc\n-a\n+b\n@@ -42,0 +43 @@\n+c\n'
        self.assertEqual(dict(features['touches'](patch)),{(b'a.py',12,b'-'):[b'a'],(b'a.py',12,b'+'):[b'b'],(b'a.py',42,b'+'):[b'c']})
    def test_no_prompt(self):
        op=features['signature']
        self.assertEqual(op('read',{'file_path':'/testbed/aa.py','offset':45},False),op('bash',{'command':'cat aa.py','description':'ignored'},False))
        self.assertEqual(op('bash',{'command':'apis.phone.login(1)'},True),op('bash',{'command':'apis.phone.login(2)'},True))

if __name__=='__main__': unittest.main()
