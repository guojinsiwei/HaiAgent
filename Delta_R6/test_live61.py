"""Offline regression on frozen, non-secret receipts. No new model calls."""
import json
import unittest
from pathlib import Path
if __package__:
    from .learn61 import fit_review
else:
    from learn61 import fit_review

ROOT = Path(__file__).parent
def load(name):
    return json.loads((ROOT/name).read_bytes())


class RecordedReview(unittest.TestCase):
    def test_training_only_refit(self):
        rows=load('audit/history-r6.json')['rows']
        screen=load('receipts61/screen61.json')
        refit=load('receipts61/review-next.json')
        initial=fit_review(rows,screen)
        self.assertEqual(initial,load('receipts61/review-initial.json'))
        self.assertEqual(len(screen),268)
        self.assertEqual(fit_review(rows,screen,refit['feedback']),refit['model'])
        self.assertEqual(refit['model'],initial)
        self.assertTrue(all(not r['trace']['requested'] for r in refit['feedback']))
        live=load('receipts61/validation-results.json')['rows']
        self.assertFalse({r['row']['group'] for r in live} & {r['group'] for r in rows})
        with self.assertRaises(ValueError):
            fit_review(rows,screen,[{**refit['feedback'][0],'split':'validation'}])

    def test_live_bokeh(self):
        runs=load('receipts61/validation-results.json')['rows']
        r,=[z for z in runs if z['task']=='swegym:bokeh__bokeh-13636']
        self.assertEqual((r['trace']['kind'],r['trace']['signal']),('revisit','different_observation'))
        self.assertEqual((r['candidate']['score'],r['candidate']['tokens']),(1,436151))
        self.assertEqual(r['prefix']['tokens']+r['physical'],r['candidate']['tokens'])
        self.assertEqual(r['policy']['r6']['reviewPolicy'],load('receipts61/review-next.json')['id'])
        self.assertTrue(all(r['trace'][k] for k in ('requested','accepted','delivered','executed','feedback')))
        self.assertEqual(sum(v['count'] for v in r['candidate']['versions']),19)
