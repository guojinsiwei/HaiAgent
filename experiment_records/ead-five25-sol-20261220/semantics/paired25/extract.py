"""Run over stdin in the existing campaign root. No writes on server, no task execution."""
import contextlib,io,json,sys,hashlib,collections
from pathlib import Path
with contextlib.redirect_stdout(io.StringIO()):
    import status_repaired as s
    import snapshot25 as orig
assert len(s.res)==50
campaign=orig.MAN
tasks=list(dict.fromkeys(j['task'] for j in campaign['schedule']))
out=dict(experiment=campaign['experiment'],at=orig.now(),rows=[])
for x in s.res:
    p=(s.H if x['source'] in ('original','regrade') else s.R)/'runs'/x['trial']
    task=x['task']
    job=orig.MAN['schedule'][next(i for i,j in enumerate(orig.MAN['schedule']) if j['task']==task and j['arm']==x['arm'])]
    assert task==job['task']
    phys=[r for r in orig.lines(p/'physical.jsonl') if r['event']=='ok' and r['role']=='solver']
    assert phys and all(x['trial']==q['trial'] and x['arm']==q['arm'] and q['task']==task for q in phys)
    calls=phys[:10]
    steps=[];ids={}
    for h in orig.lines(p/'audit/dsh.jsonl'):
        typ=h.get('type')
        if typ=='status' and h.get('phase')=='step_start':
            if len(steps)>=len(calls):break
            q=calls[len(steps)]
            steps.append(dict(i=len(steps)+1,actions=[],**{k:q.get(k) for k in ['uid','step','logical','temperature','requested','returned','version','snapshot','fingerprint','endpoint','finished','toolnames']}))
        elif typ=='tool_call' and not h.get('tool','').startswith('kz_'):
            arg=h.get('input',{});tool=h['tool']
            hkey=orig.sha(json.dumps([tool,{k:v for k,v in arg.items() if k!='description'}],sort_keys=True).encode())
            act=dict(id=len(ids)+1,step=len(steps),name=tool,code=orig.clip(json.dumps(arg,ensure_ascii=False),1300),key=hkey,event=h['callId'])
            assert h['callId'] not in ids
            ids[h['callId']]=act
            steps[-1]['actions'].append(act)
        elif typ=='tool_result' and h.get('callId') in ids:
            act=ids[h['callId']]
            act.update(status=h['status'],out=orig.clip(h.get('result',''),1100),receipt=orig.sha(str(h.get('result')).encode()))
    issues=[]
    for i,st in enumerate(steps):
        if [a['name'] for a in st['actions']]!=[t for t in st['toolnames'] if not t.startswith('kz_')]:issues.append(('toolnames',i+1))
        if any('receipt' not in a for a in st['actions']):issues.append(('receipt',i+1))
    if len(steps)!=len(calls):issues.append(('n',len(steps),len(calls)))
    out['rows'].append(dict(n=tasks.index(task)+1,task=task,arm=x['arm'],trial=x['trial'],issues=issues,steps=steps))
print(json.dumps(out,ensure_ascii=True,separators=(',',':')))
