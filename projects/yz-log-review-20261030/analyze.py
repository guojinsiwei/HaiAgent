from pathlib import Path
import collections, json, statistics
R=Path(__file__).parent/'snapshot'
def read(p):
    try:return json.loads(p.read_text(encoding='utf-8'))
    except (OSError,ValueError):return {}
def lines(p):
    if not p.exists():return []
    out=[]
    for line in p.read_text(encoding='utf-8').splitlines():
        try:out.append(json.loads(line))
        except ValueError:pass
    return out
def stats(v):
    return dict(n=len(v),sum=sum(v),median=statistics.median(v),max=max(v)) if v else {}
rows=[]
for ent in read(R/'index.json'):
    d=R/ent['local']; c=read(d/'controller.json'); a=lines(d/'agent.jsonl'); v=read(d/'result.json')
    ev=c.get('events',[]); counts=collections.Counter(x.get('type') for x in ev)
    rejects=collections.Counter((x.get('role','solver'),x.get('reason','')) for x in a if x.get('event') in ['role_protocol_rejected','solver_protocol_rejected'])
    outputs=collections.Counter(x.get('role') for x in a if x.get('event')=='role_output')
    ledger=lines(d/'cost-ledger.jsonl'); settled=[x for x in ledger if x.get('status')=='settled']
    costs=collections.Counter();calls=collections.Counter();elapsed=collections.Counter()
    for x in settled:
        k=x.get('role','unknown');costs[k]+=x.get('charge_cny',0);calls[k]+=1;elapsed[k]+=x.get('elapsed_seconds',0)
    latest={x['id']:x for x in ledger if 'id' in x}
    pending=[x for x in latest.values() if x.get('status')=='reserved']
    contexts=[x for x in ev if x.get('type')=='structured_context_supplied']; omitted=collections.Counter()
    for x in contexts:omitted.update((x.get('management') or {}).get('omitted',{}))
    routes=c.get('routeExecution',{}); hld=c.get('guiControls',c.get('hldControls',{}))
    rows.append(dict(**{k:v for k,v in ent.items() if k!='files'},instruction=c.get('instruction'),
        score=v.get('official_score'),status=v.get('agent_status'),error=v.get('error') or v.get('grading_error'),
        steps=c.get('step'),batches=v.get('executed_batches'),wall=v.get('wall_seconds'),requests=v.get('model_requests'),
        cost=v.get('accounted_cny'),has_controller=bool(c),events=dict(counts),outputs=dict(outputs),
        rejects=[dict(role=k[0],reason=k[1],n=n) for k,n in rejects.most_common()],
        route_counts=routes.get('counts',{}),costs=dict(costs),calls=dict(calls),elapsed=dict(elapsed),
        reserved_charge=sum(x.get('charge_cny',0) for x in pending),reserved_calls=len(pending),
        context_events=len(contexts),overflow=sum(bool((x.get('management') or {}).get('soft_overflow')) for x in contexts),
        omissions=dict(omitted),context_chars=stats([x['payload_chars'] for x in contexts if isinstance(x.get('payload_chars'),int)]),
        controls_keys=list(hld),controller_keys=list(c),
        converter_records=len(c.get('semanticTrace',{}).get('records',[])),
        memory_items=len(c.get('memory',{}).get('items',[]))))
def group(rs):
    combined={}
    for field in ['events','outputs','costs','calls','elapsed','route_counts','omissions']:
        ct=collections.Counter()
        for r in rs:ct.update(r[field])
        combined[field]=dict(ct)
    rej=collections.Counter()
    for r in rs:
        for x in r['rejects']:rej[(x['role'],x['reason'])]+=x['n']
    return dict(n=len(rs),with_controller=sum(r['has_controller'] for r in rs),passed=sum(r['score']==1 for r in rs),
        statuses=dict(collections.Counter(r['status'] for r in rs)),
        steps=stats([r['steps'] for r in rs if isinstance(r['steps'],int)]),
        overflow_tasks=sum(r['overflow']>0 for r in rs),overflow_events=sum(r['overflow'] for r in rs),
        context_events=sum(r['context_events'] for r in rs),
        rejects=[dict(role=k[0],reason=k[1],n=n) for k,n in rej.most_common()],**combined)
groups={'selected':group([r for r in rows if r['selected']]),'new_attempts':group([r for r in rows if r['release'].startswith('yz-')])}
for release in sorted({r['release'] for r in rows}):groups[release]=group([r for r in rows if r['release']==release])
out=dict(manifest=read(R/'manifest.json'),groups=groups,rows=rows)
(R.parent/'analysis.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(dict(manifest=out['manifest'],groups={k:{x:v for x,v in g.items() if x not in ['events','omissions','elapsed']} for k,g in groups.items()}),ensure_ascii=False))
