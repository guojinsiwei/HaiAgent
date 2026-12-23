"""Run with python -B test_cutoff_limits.py on surf3. Read-only, no API, Docker or solver."""
import unittest
from unittest.mock import patch
try:
    import cutoff25_v2 as c
except ModuleNotFoundError as exc:
    if exc.name != 'cutoff25_v2':raise
    import cutoff25 as c

class LimitRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan=c.read(c.H/'campaign.json')['plan']
        cls.rows=c.read(c.R/'campaign.json')['schedule']
        cls.no_grade=next(j for j in cls.rows if j['id'].startswith('f5cde88'))
        cls.delta=next(j for j in cls.rows if j['id'].startswith('a74b16f2'))
        cls.ead=next(j for j in cls.rows if j['id'].startswith('b777011c'))
    def check_job(self,j):
        return c.check(j,c.R/'runs'/j['id'],self.plan)
    def test_dsh_cap(self):
        for j in self.rows:
            if j['id'][:8]in('a74b16f2','0b9911d5','99f15a12','bbc68c6e'):
                proof=self.check_job(j)['cap_proof']
                self.assertEqual((proof['signal'],proof['attempts'],proof['posted']),('dsh',400,400))
    def test_pre_post_timeout(self):
        proof=self.check_job(self.ead)['cap_proof']
        self.assertEqual((proof['signal'],proof['attempts'],proof['posted']),('gateway',400,399))
    def test_http_failure(self):
        self.assertIsNone(self.check_job(self.no_grade))
    def test_old_gate(self):
        first=next(j for j in self.rows if j['id'].startswith('ff4ef597'))
        self.assertEqual('requests',self.check_job(first)['limit'])
        timed=next(j for j in self.rows if j['id'].startswith('65ac1308'))
        self.assertEqual('time',self.check_job(timed)['limit'])
    def test_nonlimit(self):
        root=c.R/'runs'/self.delta['id']
        self.assertIsNone(c.request_cap(root,401,'','solver stopped 1'))
        self.assertIsNone(c.request_cap(root,400,'','solver stopped 2'))
        self.assertIsNone(c.request_cap(root,400,'HTTP 400','provider or time limit stop'))
    def test_unmatched_uid(self):
        root=c.R/'runs'/self.delta['id']
        original=c.events
        def corrupt(path):
            rows=original(path)
            if path.name=='physical.jsonl':rows[-1]['uid']='wrong'
            return rows
        with patch.object(c,'events',corrupt):
            self.assertIsNone(c.request_cap(root,400,'','solver stopped 1'))
    def test_protect_official(self):
        sample=next(j for j in self.rows if (c.R/'runs'/j['id']/'audit/official.json').is_file())
        self.assertIsNone(self.check_job(sample))
if __name__=='__main__':unittest.main()

