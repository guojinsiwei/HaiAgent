from pathlib import Path
import collections,json,statistics,sys
sys.stdout.reconfigure(encoding='utf-8')
R=Path(__file__).parent/'semantic-audit/yz-semantic-audit-20261030-103405'
read=lambda p:json.loads(p.read_text(encoding='utf-8'))
a=read(R/'analysis.json');selected={e['selected'] for e in read(R/'cohort.json')}
rows=[r for r in a['rows'] if r['local'] in selected and r['release'] in ['kam-yz-engineering-rerun-20261029','kam-yz-login-repair-20261030']]
items=[]
for row in rows:
    d=R/row['local'];c=read(d/'controller.json');agent=[json.loads(l) for l in (d/'agent.jsonl').read_text(encoding='utf-8').splitlines()]
    ctl=c.get('guiControls',{});contexts=[e for e in c.get('events',[]) if e.get('type')=='structured_context_supplied' and e.get('role')=='solver']
    actions=c.get('memoryOutcomes',[]);reviews=[x for x in actions if isinstance(x.get('semantic_result'),dict)]
    mem=c.get('memory',{}).get('items',[])
    probes=ctl.get('experiments',[])
    if ctl.get('activeExperiment'):probes=[*probes,ctl['activeExperiment']]
    batches=[e for e in agent if e.get('event')=='planner_semantic_refresh']
    obj_bindings=[b for b in ctl.get('bindings',{}).values() if b.get('objects')]
    values=dict(task=row['task'],benchmark=row['benchmark'],local=row['local'],score=row['score'],
        objects=len(ctl.get('objects',{})),subgoals=len(ctl.get('goals',{})),experiments=len(probes),
        memory_object_bindings=len(obj_bindings),memory_disputes=len(ctl.get('disputes',{})),
        native_rejections=ctl.get('clock',{}).get('rejections',0),
        accepted_hld_updates=sum(e.get('event')=='solver_control_result' for e in agent),
        memories=len(mem),memory_actions=len(actions),memory_actions_reviewed=len(reviews),
        memory_action_reviews=dict(collections.Counter(x['semantic_result']['outcome'] for x in reviews)),
        solver_contexts=len(contexts),soft_overflows=sum(bool((e.get('management') or {}).get('soft_overflow')) for e in contexts),
        context_chars=[e['payload_chars'] for e in contexts],
        contexts_omitting_all_semantic_records=sum((e.get('management') or {}).get('omitted',{}).get('semantic_trace.records',0)>=16 for e in contexts),
        solver_inputs=[e for e in agent if e.get('event')=='structured_solver_input'],
        planner_refresh_batches=sum(e.get('batches',0) for e in batches))
    items.append(values)
summary={'tasks':len(items)}
for field in ['objects','subgoals','experiments','memory_object_bindings','memory_disputes','native_rejections','accepted_hld_updates',
    'memories','memory_actions','memory_actions_reviewed','solver_contexts','soft_overflows','contexts_omitting_all_semantic_records','planner_refresh_batches']:
    summary[field]={'tasks':sum(x[field]>0 for x in items),'total':sum(x[field] for x in items)}
chars=[n for x in items for n in x['context_chars']]
summary['context_chars']={'median':statistics.median(chars),'p95':sorted(chars)[int(.95*len(chars))],'max':max(chars)}
reviews=collections.Counter()
for x in items:reviews.update(x['memory_action_reviews'])
summary['memory_action_reviews']=dict(reviews)
summary['control_tasks']=[{k:x[k] for k in ['task','objects','subgoals','experiments','memory_object_bindings','memory_disputes']} for x in items if x['objects'] or x['subgoals'] or x['experiments']]
result=dict(summary=summary,rows=items)
(R/'mechanism-details.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False,indent=2))
