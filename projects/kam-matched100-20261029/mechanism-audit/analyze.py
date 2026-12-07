from pathlib import Path
import collections,json
R=Path(__file__).resolve().parent/'kam-mechanism-audit-20261029-141926'
rows=[];all_events=collections.Counter();rejections=collections.Counter();examples={}
def read(p):
    try:return json.loads(p.read_text())
    except (ValueError,OSError):return {}
for b in ['osworld','webarena_verified']:
 for d in sorted((R/b).iterdir()):
    c=read(d/'controller.json');agent=[]
    if (d/'agent.jsonl').exists():
      for line in (d/'agent.jsonl').read_text().splitlines():
       try:agent.append(json.loads(line))
       except ValueError:pass
    ce=c.get('events',[]);types=collections.Counter(e.get('type',e.get('event')) for e in ce);all_events.update(types)
    for e in ce:examples.setdefault(e.get('type',e.get('event')),e)
    outputs=collections.Counter(e.get('role') for e in agent if e.get('event')=='role_output')
    reject=collections.Counter(e.get('role') for e in agent if e.get('event')=='role_protocol_rejected')
    for e in agent:
      if e.get('event')=='role_protocol_rejected':rejections[(e.get('role'),e.get('reason'))]+=1
    planner=c.get('planner',{});mem=c.get('memory',{});sem=c.get('semanticTrace',{})
    monitors=[e for e in c.get('feedback',[]) if e.get('role')=='monitor']
    rows.append(dict(benchmark=b,task=d.name,instruction=c.get('instruction'),step=c.get('step',0),score=read(d/'result.json').get('official_score'),controller=bool(c),roles=dict(outputs),rejections=dict(reject),events=dict(types),planner_calls=planner.get('calls',0),routes=planner.get('totalGenerated',0),switches=planner.get('switches',0),history=planner.get('history',[]),memory_items=len(mem.get('items',[])),memory_effects=len(c.get('memoryEffects',[])),memory_outcomes=len(c.get('memoryOutcomes',[])),monitor_verdicts=dict(collections.Counter(e.get('verdict') for e in monitors)),semantic_keys=list(sem),pending=planner.get('pending')))
summary={}
for b in ['osworld','webarena_verified']:
 r=[x for x in rows if x['benchmark']==b];summary[b]={k:sum(x[k] for x in r) for k in ['step','planner_calls','routes','switches','memory_items','memory_effects','memory_outcomes']}
 summary[b].update(tasks=len(r),with_steps=sum(x['step']>0 for x in r),with_routes=sum(x['routes']>0 for x in r),with_switches=sum(x['switches']>0 for x in r))
 for key in ['roles','rejections','monitor_verdicts']:
  cnt=collections.Counter()
  for x in r:cnt.update(x[key])
  summary[b][key]=dict(cnt)
out={'summary':summary,'events':dict(all_events),'rejections':[{'role':k[0],'reason':k[1],'count':v} for k,v in rejections.most_common()],'rows':rows,'event_examples':examples}
(R.parent/'analysis.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'summary':summary,'events':dict(all_events),'rejections':out['rejections'][:16],'switch_tasks':[{k:x[k] for k in ['benchmark','task','step','score','switches']} for x in rows if x['switches']]},ensure_ascii=False,indent=2))
