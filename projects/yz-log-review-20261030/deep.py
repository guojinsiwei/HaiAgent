from pathlib import Path
import json,collections,re
R=Path(__file__).parent;S=R/'snapshot'
idx=json.loads((S/'index.json').read_text(encoding='utf-8'))
data=json.loads((R/'analysis.json').read_text(encoding='utf-8'))
def load(p):return json.loads(p.read_text(encoding='utf-8'))
def parsed(s):
    try:return json.loads(s.strip().removeprefix('```json').removeprefix('```').removesuffix('```').strip())
    except ValueError:return {}
def refs(v):
    if isinstance(v,dict):
        for k,x in v.items():
            if k=='evidence_ids' and isinstance(x,list):yield from x
            else:yield from refs(x)
    elif isinstance(v,list):
        for x in v:yield from refs(x)
rejections=[];cases={};ready=[]
for e in idx:
    d=S/e['local']
    if not (d/'agent.jsonl').exists():continue
    a=[json.loads(l) for l in (d/'agent.jsonl').read_text(encoding='utf-8').splitlines()]
    c=load(d/'controller.json'); key=e['release']+'/'+e['task']
    if e['selected']:
        for i,x in enumerate(a):
            if x.get('event')=='role_protocol_rejected' and x.get('reason')=='unknown or missing evidence IDs':
                prev=next((v for v in reversed(a[:i]) if v.get('event')=='role_output'),{})
                rr=list(refs(parsed(prev.get('output',''))))
                rejections.append(dict(task=e['task'],role=x.get('role'),refs=rr,F_refs=[r for r in rr if isinstance(r,str) and r.startswith('F')]))
        ready.extend(x for x in c.get('events',[]) if x.get('type')=='planner_semantic_readiness')
    wanted=['0f84','358aa','08c734','247','269','115','793','301','313','492','636','7a4e','548']
    if any(e['task'].startswith(t) for t in wanted):
        outputs=[(i,x) for i,x in enumerate(a) if x.get('event')=='solver_output']
        rejects=[(i,x) for i,x in enumerate(a) if x.get('event')=='solver_protocol_rejected']
        cases[key]=dict(instruction=c.get('instruction'),source=e['source'],selected=e['selected'],
            initial_goals=c.get('obligations'),final_review=c.get('review'),
            semantic=c.get('semanticTrace',{}).get('records',[]),
            solver_rejections=[dict(index=i,reason=x.get('reason'),preceding=next((v.get('output') for v in reversed(a[:i]) if v.get('event')=='solver_output'),None)) for i,x in rejects],
            final_solver=outputs[-3:],role_errors=c.get('roleErrors'),goal_issues=c.get('goalIssues'),
            route=c.get('routeExecution'),controls=c.get('guiControls'),
            events=collections.Counter(x.get('event') for x in a))
selected=[r for r in data['rows'] if r['selected']]
new=[r for r in data['rows'] if r['release'].startswith('yz-')]
def summary(rs):
    return dict(attempts=len(rs),rejects_by_role=dict(collections.Counter({role:sum(x['n'] for r in rs for x in r['rejects'] if x['role']==role) for role in ['planner','monitor','critic','solver','converter']})),
        outputs=dict(sum((collections.Counter(r['outputs']) for r in rs),collections.Counter())),
        tasks_with_rejection=sum(bool(r['rejects']) for r in rs),
        matched_implementation_rejections=sum(x['n'] for r in rs for x in r['rejects'] if 'contracted native action sequence' in x['reason']),
        accepted_zero=[dict(task=r['task'],benchmark=r['benchmark'],release=r['release']) for r in rs if r['status']=='visually_accepted' and r['score']==0])
out=dict(selected=summary(selected),new=summary(new),unknown_ref_rejections=len(rejections),
    unknown_ref_rejections_with_F=sum(bool(x['F_refs']) for x in rejections),
    readiness=dict(n=len(ready),complete=sum(bool(x.get('complete')) for x in ready)),
    unknown_refs=rejections,cases=cases)
(R/'deep-analysis.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in out.items() if k not in ['cases','unknown_refs']},ensure_ascii=False,indent=2))
