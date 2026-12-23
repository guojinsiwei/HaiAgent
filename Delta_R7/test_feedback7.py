"""Offline checks for the event join and Python-to-Node policy handoff."""
import json
from pathlib import Path
import subprocess
import unittest

if __package__:
    from .feedback7 import matches, trace
    from .learn import fit, choose
    from .test_learn import pair, STATE
else:
    from feedback7 import matches, trace
    from learn import fit, choose
    from test_learn import pair, STATE


class Feedback(unittest.TestCase):
    def test_handoff(self):
        opts=dict(axis='target',memory='recheck',route='reconsider')
        samples=[pair(i, **opts) for i in range(4)]
        model=fit(samples)
        states=[STATE,dict(STATE,memory='none'),dict(STATE,progress='advancing')]
        expected=[choose(model,'swegym',s) for s in states]
        self.assertEqual(expected[0],dict(action='contrast',preference=opts))
        program="""import {choose} from './explore.mjs';
          import {readFileSync} from 'node:fs';
          const [model,states]=JSON.parse(readFileSync(0));
          console.log(JSON.stringify(states.map(s=>choose(model,'swegym',s))));"""
        actual=subprocess.check_output(['node','--input-type=module','-e',program],
                 input=json.dumps([dict(rules=model['rules']),states]).encode(),
                 cwd=Path(__file__).resolve().parent)
        self.assertEqual(json.loads(actual),expected)

    def test_only_values_count(self):
        row={'tool':'grep','command':'grep '+json.dumps({'pattern':r'foo\(bar'})}
        self.assertTrue(matches(row,r'foo\(bar'))
        self.assertFalse(matches(row,'pattern'))

    def test_prediction_is_not_execution(self):
        rule=dict(when=STATE,action='contrast',preference={})
        job={'policy':{'r6':{'r7':{'rules':[rule]}}},'action':'contrast'}
        d=dict(lookback=1,features=STATE,observations=['E3'],memories=[],at='opening',
               action='contrast',anchor='E3',revision=1,route='D1',preference={})
        log=[dict(event='train_decision',r7=d),dict(event='r7_decision',**d),
             dict(event='r7_prediction',trial=dict(basis='E3',tool='read',axis='target',
                 memory=None,locator='mod.py'),**d),dict(event='r7_delivered',messageId='1',**d)]
        self.assertFalse(trace(job,log)['observed'])
        log.extend([dict(event='r7_observed',id='E4',tool='read',callId='ok',**d),
                    dict(event='outcome',evidence=dict(id='E4',tool='read',callId='ok',
                        semanticRoute='D1',command='read {"path":"mod.py"}',executed=True,
                        complete=True,before='s',after='s'))])
        self.assertTrue(trace(job,log)['observed'])
        self.assertFalse(trace(job,log)['reviewed'])
        log[-1]['evidence']['callId']='wrong'
        with self.assertRaises(ValueError):
            trace(job,log)
