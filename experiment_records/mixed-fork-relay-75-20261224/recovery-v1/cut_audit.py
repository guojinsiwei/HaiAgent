"""Retrospective audit only. No access by solver, scheduler, or memory builder."""
from pathlib import Path
from collections import Counter
import json,hashlib,sys
from maintenance import B,read,rows,latest
sys.path.insert(0,str(B))
from infra_tb import serial,sha

def audit():
    history=read(B/'targets.json')
    smoke=read(B/'verified.json')
    assert smoke['plan']==read(B/'design.json')['id']
    pre=B/smoke['folder']
    cases={};byid={j['id']:j for j in read(B/'schedule.json')}
    tags={'log-summary-date-ranges':'illegal reference to variable s','cancel-async-tasks':'AssertionError: []',
          '31dc501_2':'module is not allowed: apis','b6d1104_1':'module is not allowed: apis',
          'cs61_fa24_ants':'AssertionError'}
    for pt in history:
        t=pt['task'];s=pt['source'];d=Path(s['run']);a=d/'parent/audit';c=pt['cut']
        out=read(d/'outcome.json');score=read(a/'official.json')['score']
        assert out['score']==score==0 and out['status']=='scored'
        raw=(a/'dsh.jsonl').read_bytes()
        assert sha(raw[:s['prefix_bytes']])==s['prefix_sha256']
        tool=[v for v in rows(a/'dsh.jsonl') if v['type']=='tool_result']
        hit=[i for i,v in enumerate(tool,1) if tags[t] in str(v['result'])]
        assert hit and c in hit
        grades={read(q/'job.json')['arm']:read(q/'audit/official.json')['score']
          for q in pre.iterdir() if (q/'job.json').exists() and read(q/'job.json')['task']==t}
        assert len(grades)==3 and not any(grades.values())
        case=dict(original=d.name,agent=s['label'],model=sorted({v['returned'] for v in s['versions'] if v['role']=='solver'}),
           score=score,cut=c,original_receipts=len(tool),marker=tags[t],marker_index=hit,
           same_marker_earlier=sum(i<c for i in hit),same_marker_later=sum(i>c for i in hit),
           prefix_len=len(pt['records']),precheck=grades,grades=[])
        if pt['benchmark']=='appworld':
            grade=read(d/'parent/scratch/grade/result.json')
            case['original_tests']=[grade['pass_count'],grade['total_count']]
        elif pt['benchmark']=='tb21':
            test=read(a/'benchmark-receipt.json')['tests'];case['original_tests']=[test['passed'],test['tests']]
            if t=='log-summary-date-ranges':
                case['csv_at_next_step']='validated_rows=16' in tool[c]['result'] and 'summary.csv' in tool[c+1]['result']
        if t=='cs61_fa24_ants':
            inputs={v['callId']:v['input'] for v in rows(a/'dsh.jsonl') if v['type']=='tool_call'}
            case['entrance_assertion_calls']=[i for i in hit if 'entrance' in inputs[tool[i-1]['callId']].get('command','')]
        seen=set()
        for f in [B/'runs',*sorted((B/'restarts').iterdir())]:
            for official in f.glob('*/audit/official.json'):
                folder=official.parents[1]
                j=byid[folder.name]
                if j['task']!=t:continue
                assert j['id'] not in seen
                seen.add(j['id'])
                begin=read(folder/'started.json');i=read(folder/'audit/device/identity.json')
                sol=read(folder/'solved.json')
                assert j['point']==pt['id']==i['point']==begin['point']==sol['point']
                assert begin['history']==i['prefix']==sha(serial(pt['records']))
                case['grades'].append([j['arm'],j['repeat'],read(official)['score'],sol['turns'],sol['tools']])
        cases[t]=case
    return cases
if __name__=='__main__':print(json.dumps(audit(),ensure_ascii=False))
