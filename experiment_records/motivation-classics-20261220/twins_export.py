"""Export only decisions, coverage and aggregate call metadata."""
from twins import *
from collections import Counter
def export():
    import twins
    twins.p=p=design()
    ledger={};models=Counter();errors=Counter();seen=set()
    for f in D.rglob('calls.jsonl'):
        for s in f.read_bytes().splitlines():
            r=json.loads(s)
            ledger[r['uid']]=r
    tok=0;missing=0
    for r in ledger.values():
        models[tuple(r.get(k) for k in ('role','event','model_requested','model_returned','version','system_fingerprint','peer'))]+=1
        if r['event']=='error':errors[r['error']]+=1
        if r.get('usage'):tok+=r['usage']['total_tokens']
        else:missing+=1
    rows=[];partial=[]
    for j in p['jobs']:
        d=D/'decisions'/j['target']/j['arm']/str(j['rep'])
        if not (d/'done.json').exists():
            partial.append(dict(**j,decisions=[read(d/'stage0.json')['order']] if (d/'stage0.json').exists() else []))
            continue
        q=read(d/'done.json')
        assert q['plan']==p['id'] and all(q[k]==v for k,v in j.items())
        ctx=make(j)
        for phase,decision in enumerate(q['decisions']):
            result=read(d/f'stage{phase}.json')
            assert result['input_sha']==sha(serial(ctx)) and result['order']==decision
            records=[json.loads(s)for s in (d/'calls.jsonl').read_bytes().splitlines()]
            sent=[r for r in records if r['step']==phase and r['event']=='ok']
            assert len(sent)==1
            z=read(d/'exchanges'/(sent[0]['uid']+'.json'))
            assert z['text']==result['raw'] and z['body']['messages']==ctx and z['body']['temperature']==.3
            ctx.extend([dict(role='assistant',content=z['text']),dict(role='user',content=FOLLOW+ITEMS[j['target']]['goal'][:1600])])
        rows.append(q)
    summary=dict(plan=p['id'],time=now(),n=len(rows),partial=len(partial),malformed=sum(not all(q['decisions']) for q in rows),
                 known=tok,usage_absent=missing,fees_and_unknown_reserves=sum(r.get('charge',r.get('reserve',0))for r in ledger.values()),errors=errors,
                 models=[dict(values=k,n=n)for k,n in models.items()])
    print(summary)
    save(D/'results.json',dict(**summary,rows=rows,incomplete=partial))
if __name__=='__main__':export()
