"""Offline cohort, contamination, feedback and release checks."""
import json
import unittest
import numpy as np
from learn12 import (HERE,verified,compare,summarize,metric,examples,fit,predict,
                     replay,read,digest,sha,lookup_actions)

class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data=verified(HERE)
        cls.names=data['features'];cls.rows=data['rows']
        cls.groups=compare(cls.rows)

    def test_verified_pairs(self):
        s=summarize(self.groups)
        self.assertEqual((s['comparable'],s['single'],s['with_native'],s['discordant']),(157,17,134,5))
        self.assertTrue(all(g['phase']=='opening' for g in self.groups if len(set(g['scores'].values()))>1))
        self.assertEqual(len({r['task'] for r in self.rows if r['points']}),173)

    def test_different_context_cannot_be_paired(self):
        key=next(g['key'] for g in self.groups if len(g['scores'])==2)
        a,b=[r for r in self.rows if r['fork'] and r['fork']['key']==key]
        b=dict(b,points=[dict(p,x='0'*len(self.names)) for p in b['points']])
        with self.assertRaisesRegex(ValueError,'diverged'):compare([a,b])
        with self.assertRaisesRegex(ValueError,'duplicate'):compare([a,a])

    def test_assignment_abstains_without_evidence(self):
        groups=[dict(key='k',scores={'native':1,'contrast':0})]
        missed=replay(groups,{'k':'deepen'})
        self.assertEqual((missed['unsupported'],missed['loss'],missed['tie']),(1,0,0))
        self.assertEqual(replay(groups,{'k':'native'})['aligned'],0)
        self.assertEqual(replay(groups,{'k':'contrast'})['loss'],1)

    def test_ties_do_not_teach_preferences(self):
        data=examples(self.rows)
        tied=[g for g in self.groups if len(set(g['scores'].values()))==1]
        raw=metric(self.names,data,self.groups,False)
        np.testing.assert_array_equal(raw,metric(self.names,data,tied,True))
        self.assertFalse(np.array_equal(raw,metric(self.names,data,self.groups,True)))
        self.assertEqual(raw[self.names.index('memory')],0)

    def test_no_row_metadata_inference(self):
        candidate=read(HERE/'artifacts/model.json')
        other=[dict(g,domain='changed',task='changed',scores={}) for g in self.groups]
        self.assertEqual(predict(candidate,other,self.names),predict(candidate,self.groups,self.names))
        self.assertTrue(set(candidate)=={'min_similarity','weights','clusters'})
        self.assertTrue(all(set(c)=={'id','phase','center','steps','min_similarity'} for c in candidate['clusters']))
        self.assertEqual(lookup_actions(candidate,'opening',['0'*len(self.names)],self.names),['native'])

    def test_frozen_model_repeat_and_runtime(self):
        repeat,_=fit(self.rows,self.names)
        model=read(HERE/'artifacts/model.json')
        report=read(HERE/'artifacts/report.json')
        self.assertEqual(digest(model),digest(repeat))
        self.assertEqual(digest(model),report['model'])
        self.assertEqual(report['training_code'],sha(HERE/'learn12.py'))
        release=read(HERE/'bundle12/release.json')
        js=read(HERE/'artifacts/matches.json')
        self.assertEqual(sha(HERE/'artifacts/model.json'),release['model_sha256'])
        self.assertEqual(release['source'],js['source'])
        for phase,subset in js['by_phase'].items():
            bits=[p['x'] for r in self.rows for p in r['points'] if p['phase']==phase]
            actions=lookup_actions(model,phase,bits,self.names)
            self.assertEqual(sum(a!='native' for a in actions),subset.get('match',0))
            self.assertEqual(digest(actions),js['actions_sha256'][phase])

if __name__=='__main__':unittest.main()
