"""Offline, read-only mechanism audit of selected effective experiment attempts."""
import json, subprocess, collections, datetime, hashlib
from pathlib import Path
B=Path('/mnt/sdb/home/lizh639')
def read(p):
    try:return json.loads(Path(p).read_text())
    except (FileNotFoundError,ValueError):return {}
def vals(x):return list(x.values()) if isinstance(x,dict) else (x or [])
def effective(name,fn):
    code=f'import sys,json;sys.path.insert(0,{str(B/name)!r});import effective_status;print(json.dumps(effective_status.{fn}()))'
    return json.loads(subprocess.check_output(['python3','-c',code],text=True))
selected=[]
def add(group,row,live,score=None):
    selected.append(dict(group=group,arm=row['arm'],task=row['task'],job=row.get('job',''),live=str(live),score=score,run_state=row.get('state')))
def tb(group,rows):
    for r in rows:
        result=r.get('result') or {}
        if result.get('trial'):add(group,r,Path(result['trial'])/'agent/live',result.get('reward'))
tb('TB2-50',effective('tb2-hld-recuris50-20261020','status')['rows'])
rs=read(B/'tb2-hld-recuris39-20261021/health.json')['rows'];rs={(r['arm'],r['task']):r for r in rs}
for name in ['tb2-hld-recuris39-repair4-20261021','tb2-hld-polyglot-repair5-20261021']:
    for r in vals(read(B/name/'health.json').get('rows')):
        if r.get('result',{}).get('trial'):rs[r['arm'],r['task']]=r
tb('TB2-39',list(rs.values()))
tb('TB4-7',read(B/'tb4-hld-recuris7-20261019/health.json')['rows'])
tb('TB2-AB10',read(B/'tb2-hld-old-new10-20261019/health.json')['rows'])
for name,group in [('appworld-hld-recuris70-20261020','AppWorld-70'),('alfworld-hld-recuris-20261022','ALFWorld-80')]:
    for f in sorted((B/name/'jobs').glob('*/summary.json')):
        if (f.parent/'user-stop.json').exists():continue
        r=read(f);add(group,r,f.parent/'audit',int(r['official_success']) if r.get('official_success') is not None else None)
for r in read(B/'hld-recuris-expansion-20261020/historical-appworld30.json')['selected']:
    add('AppWorld-history30',r,Path(r['source_file']).parent/'audit',int(r['success']))
for name,group in [('swepro-hld-recuris15-20261019','SWEPro-15'),('swepro-hld-ab5-20261020','SWEPro-AB5')]:
    for job,r in read(B/name/'health.json')['rows'].items():
        r=dict(r,job=job);p=B/name/'jobs'/job
        add(group,r,p/'live',read(p/'grade/result.json').get('reward',r.get('reward')))

records=[]
for s in selected:
    live=Path(s['live']);hld=s['arm'] not in ['recuris']
    files=sorted((live/'kz').glob('*.jsonl')) if hld else [live/'recuris/events.jsonl']
    files=[p for p in files if p.exists()]
    r=dict(s,log_files=[str(p) for p in files],log_bytes=sum(p.stat().st_size for p in files))
    counts=collections.Counter();roles=collections.Counter();done_roles=collections.Counter();monitor=collections.Counter();switch=collections.Counter();triggers=collections.Counter();errors=collections.Counter();verdict=collections.Counter();ops=collections.Counter();decisions=collections.Counter();first_review=None;after_review=0;requests=0;examples=[];seen=set();last_panel={}
    for f in files:
        r.setdefault('sha256',{})[str(f)]=hashlib.sha256(f.read_bytes()).hexdigest()
        for line_number,l in enumerate(open(f),1):
            try:e=json.loads(l)
            except ValueError:counts['invalid_json_lines']+=1;continue
            if 'commitSeq' in e:
                key=(e.get('session'),e.get('commitSeq'),e.get('eventIndex'))
                if key in seen:continue
                seen.add(key)
            t=e.get('event','?');counts[t]+=1
            if t=='role_request':roles[e.get('role','?')]+=1
            if t=='request_completed':
                done_roles[e.get('role','?')]+=1;requests+=1
                if first_review:after_review+=1
            if t=='llm_stream_end':done_roles[e.get('role','?')]+=1
            if t=='llm_stream_start':roles[e.get('role','?')]+=1
            if t=='monitor_review':monitor[e.get('review',{}).get('verdict','?')]+=1
            if t=='semantic_route_switched':switch[(e.get('trigger') or {}).get('kind','?')]+=1
            if t=='semantic_planner_started':triggers[(e.get('trigger') or {}).get('kind','?')]+=1
            if t=='completion_intent' and first_review is None:first_review=e.get('time')
            if t=='completion_review':verdict[e.get('critic',{}).get('decision','?')]+=1
            if t=='advisor_trigger':counts['advisor_auto' if e.get('automatic') else 'advisor_requested']+=1
            if t=='advisor_response':
                for a in e.get('answer',{}).get('alternatives',[]):counts['advisor_executable_'+str(a.get('executable'))]+=1
            if t=='algorithm_operation':ops[e.get('op','?')]+=1
            if t=='verification_execution_complete':counts['verification_exit_'+str(e.get('exit_code'))]+=1
            if t=='working_commit':
                for d in e.get('decisions',[]):decisions[str(d.get('requested_status'))+':'+str(d.get('accepted'))+':'+str(d.get('reason'))]+=1
            if t=='pre_step_state':last_panel=e.get('panel',{})
            if t in ['critic_unavailable','critic_protocol_error','semantic_plan_failed','semantic_planner_failed','algorithm_error','protocol_repair','monitor_unavailable','advisor_unavailable']:
                err=e.get('error',e.get('errors',e.get('message','?')));err=json.dumps(err,ensure_ascii=False) if not isinstance(err,str) else err
                errors[t+': '+err[:180]]+=1
                if len(examples)<12:examples.append(dict(file=str(f),line=line_number,event=t,error=err[:400]))
    r.update(events=dict(counts),role_requests=dict(roles),completed_roles=dict(done_roles),monitor_verdicts=dict(monitor),switch_triggers=dict(switch),planner_triggers=dict(triggers),errors=dict(errors),critic_verdicts=dict(verdict),operations=dict(ops),working_decisions=dict(decisions),first_review=first_review,requests_after_first_review=after_review,requests_completed=requests,error_examples=examples)
    if hld:
        states=sorted((live/'kz').glob('*.json'),key=lambda p:p.stat().st_mtime)
        if states:
            d=read(states[-1]);full=d.get('full',{});core=d.get('state',{});planner=full.get('semanticPlanner',{});c=full.get('critic',{})
            r['final']=dict(state_file=str(states[-1]),memories=len(full.get('memory',{}).get('items',[])),memory_effects=full.get('memoryEffects',{}).get('stats',{}),planner_phase=planner.get('phase'),critic_decision=c.get('decision'),critic_rounds=c.get('rounds'),critic_receipts=len(c.get('receipts',[])),completion_status=full.get('completion',{}).get('status'),checkpoints=len(full.get('checkpoints',[])),rollbacks=full.get('rollbacks',0),subgoals=full.get('subgoals',{}),structured_keys=list(full.get('structured',{})),budget_stop=read(live/'budget-stop.json'))
            r['final']['subgoals']=collections.Counter(x.get('status') for x in vals(r['final']['subgoals'].get('items',[]))) if isinstance(r['final']['subgoals'],dict) else {}
    else:
        d=read(live/'recuris/state.json');panel=d.get('panel') or last_panel
        r['final']=dict(state_file=str(live/'recuris/state.json'),status=d.get('status'),faults=d.get('faults',[]),goals=collections.Counter(x.get('status') for x in panel.get('working_memory',[])),skills=len(panel.get('delivered_skills',[])))
    records.append(r)

aggregates={}
for r in records:
    key=r['group']+'/'+r['arm'];a=aggregates.setdefault(key,dict(runs=0,passed=0,missing_logs=0,events=collections.Counter(),role_requests=collections.Counter(),completed_roles=collections.Counter(),monitor_verdicts=collections.Counter(),switch_triggers=collections.Counter(),planner_triggers=collections.Counter(),errors=collections.Counter(),critic_verdicts=collections.Counter(),operations=collections.Counter(),working_decisions=collections.Counter(),final_critic=collections.Counter(),final_completion=collections.Counter(),memory_effects=collections.Counter(),memories=0,runs_with_plan=0,runs_with_switch=0,runs_with_review=0,runs_critic_accept=0,accepted_official_pass=0,runs_all_goals_done=0,all_done_official_pass=0,skills_final=0,requests_after_first_review=0,requests_completed=0))
    a['runs']+=1;a['passed']+=r['score']==1;a['missing_logs']+=not bool(r['log_files'])
    for k in ['events','role_requests','completed_roles','monitor_verdicts','switch_triggers','planner_triggers','errors','critic_verdicts','operations','working_decisions']:a[k].update(r[k])
    f=r.get('final',{});a['memories']+=f.get('memories',0);a['memory_effects'].update(f.get('memory_effects',{}));a['final_critic'][str(f.get('critic_decision'))]+=1;a['final_completion'][str(f.get('completion_status'))]+=1
    accepted=f.get('critic_decision') in ('accept','accepted','public_review_accepted')
    a['runs_with_plan']+=r['events'].get('semantic_plan_accepted',0)>0;a['runs_with_switch']+=bool(r['switch_triggers']);a['runs_with_review']+=bool(r['critic_verdicts']);a['runs_critic_accept']+=accepted;a['accepted_official_pass']+=accepted and r['score']==1
    g=f.get('goals',{});all_done=bool(g) and set(g)=={'done'};a['runs_all_goals_done']+=all_done;a['all_done_official_pass']+=all_done and r['score']==1;a['skills_final']+=f.get('skills',0)
    a['requests_after_first_review']+=r['requests_after_first_review'];a['requests_completed']+=r['requests_completed']
print(json.dumps(dict(checked_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),selection='Effective latest repaired attempts; historical retained passes separately; AB separate. No model calls.',records=records,aggregates=aggregates),ensure_ascii=False,indent=2))
