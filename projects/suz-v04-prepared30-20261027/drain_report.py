"""One-shot, read-only progress and termination audit; no inference or scheduling."""
import collections,json,math,pathlib,time
P=pathlib.Path('/data/share/lizh639');D=P/'gui-deadline600-20261027';A=D/'drain-20261027'
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
state=read(D/'queue-state.json');status=read(D/'status.json');jobs=read(D/'jobs.json');pause=read(A/'pause.json')
rows=[];summary={};problems=[]
for i,j in enumerate(jobs):
 R=P/('suz-semantic-3bench-20261027' if j['method']=='suz' else 'gui-methods-3x80-20261026/opencua-r1')
 out=R/'environments'/j['benchmark']
 if j['method']!='suz':out=out/j['method']
 out=out/('runs/androidworld' if j['benchmark']=='androidworld' else 'runs')/j['method']/j['task']
 result=read(out/'result.json');queued=state.get('done',{}).get(str(i),{});error=result.get('error') or result.get('grading_error')
 terminal=str(result.get('agent_status') or '');score=result.get('official_score');kind='normal_or_resource_limit'
 if 'SchemaError:' in str(error) or terminal.startswith('public obligation planning failed'):kind='method_protocol_failure'
 elif terminal.startswith(('unsupported GUI action','incomplete model output','empty model output')):kind='model_output_or_action_protocol_failure'
 elif queued.get('status')=='engineering_failure' or error or 'transport failed' in terminal or result.get('outcome_kind')=='engineering_failure':kind='engineering_failure'
 scored=isinstance(score,(int,float)) and math.isfinite(score)
 key=j['method']+'/'+j['benchmark'];group=summary.setdefault(key,dict(planned=50,scored=0,passed=0,running=0,not_started=0,
  engineering_failures=0,method_protocol_failures=0,model_output_or_action_protocol_failures=0))
 group['scored']+=int(scored);group['passed']+=int(scored and score>=1)
 group['running']+=sum(a['job']==i and (pathlib.Path('/proc')/str(a['pid'])).exists() for a in status.get('active',[]))
 group['not_started']+=int(i not in state.get('started',[]))
 if scored or queued:
  if kind!='normal_or_resource_limit':
   group[{'engineering_failure':'engineering_failures','method_protocol_failure':'method_protocol_failures','model_output_or_action_protocol_failure':'model_output_or_action_protocol_failures'}[kind]]+=1
   problems.append(dict(index=i,method=j['method'],benchmark=j['benchmark'],task=j['task'],kind=kind,error=error or terminal,official_score=score,
    result_path=str(out/'result.json'),retry_queued=False))
 rows.append(dict(index=i,**j,scored=scored,official_score=score,termination_kind=kind,original_result_preserved=True))
record=dict(time=time.time(),summary=summary,issues=problems,
 dispatch_stopped=(D/'STOP').exists(),started_at_pause=pause['started_count'],started_now=len(state.get('started',[])),
 active=sum(v['running'] for v in summary.values()),scored_total=sum(v['scored'] for v in summary.values()),
 new_model_calls_by_audit=0,reruns_started=0,notes='Official partial-state scores are retained. Protocol-aborted runs are explicitly separate from normal unsuccessful terminations.')
(A/'drain-progress-latest.json').write_text(json.dumps(record,ensure_ascii=False,indent=2));(A/'termination-records.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
print(json.dumps({k:v for k,v in record.items() if k!='issues'},ensure_ascii=False))
