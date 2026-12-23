import unittest
from analyze import command, surface, valid_pair_breadth, summarize, ARMS
class Statistics(unittest.TestCase):
    def test_malformed(self):
        block=chr(96)*3
        cmd=f'CHECK inspect\n{block}bash\ncat f\n{block}'
        self.assertEqual(command(cmd+cmd),'')
        self.assertEqual(command(cmd),'cat f')
        self.assertEqual(surface(['','cat f','cat f','']),dict(valid=2,distinct=1,distance=0))
    def test_rarefaction(self):
        a=dict(hypothesis='H1',discriminating='1')
        b=dict(hypothesis='H2',discriminating='1')
        n=dict(hypothesis='NONE',discriminating='0')
        self.assertIsNone(valid_pair_breadth(['','b'],[n,b]))
        self.assertEqual(valid_pair_breadth(['a','b','','c'],[a,b,n,a]),5/3)
        self.assertEqual(valid_pair_breadth(['a','b','c','d'],[a,b,a,n]),8/6)
    def test_equal_tasks(self):
        def cell(x):return {k:dict(valid=(0 if k=='fixed' else x)) for k in ARMS}
        values={('a',0):cell(1),('a',5):cell(1),('b',0):cell(3),('c',0):{'fixed':{}}}
        m=summarize(values)['ead']['valid']
        self.assertEqual(m['n'],2)
        self.assertEqual(m['delta'],2)
if __name__=='__main__':unittest.main()

