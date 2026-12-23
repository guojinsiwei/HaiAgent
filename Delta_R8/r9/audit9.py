"""Read-only review of real container preflights and their shared tool histories."""
from pathlib import Path
import json
from collections import Counter
from plan9 import ROOT,read,check,key,verified
from check9 import tested,paired
from engine import lines
from collect9 import receipt

def inspect(d,case):
    result=read(ROOT/'preflight'/key(case)/'result.json')
    a=Path(result['folder'])/'audit'
    proof=read(a/'fork9-proof.json')
    policy=case['policy']['r6']['r7']['fork9']
    check(tested(d,case) and proof['action']==policy['action'] and proof['opening']==d['opening'],'proof')
    check(proof['number']==read(a/'offline-boundary.json')['number']==d['tail']['at']+1,'number')
    events=lines(next((a/'kz').glob('*.jsonl')))
    pivot,=[i for i,e in enumerate(events) if e['event']=='fork9_ready']
    before=events[:pivot]
    after=events[pivot+1:]
    tools=[(e['name'],e['callId']) for e in before if e['event']=='tool_admitted']
    obs=[receipt(e['evidence']) for e in before if e['event']=='outcome' and e.get('evidence')]
    calls=[e['role'] for e in before if e['event']=='request_admitted']
    check(len(calls)==policy['cut']['at'] and proof['first']==next(e['role'] for e in after if e['event']=='request_admitted'),'boundary')
    if case['slot']!='control':
        payload=next(e['payload'] for e in after if e['event']=='role_request')
        check(payload['fork9']['action']==policy['action'] and payload['fork9']['opening']==d['opening'],'review')
    return tools,obs,calls,proof['view']

def audit(data):
    n=0
    for d in data:
        jobs=paired([d])
        if not all(verified(c) for c in jobs):continue
        states=[inspect(d,c) for c in jobs]
        check(states[0]==states[1]==states[2],'different pre-fork tool histories: '+d['row']['id'])
        n+=1
    return n
if __name__=='__main__':
    print('independent full histories verified',audit(read('replayed9.json')))
