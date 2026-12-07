"""Read-only paired interim report. Never calls a model or changes a queue."""
from pathlib import Path
import collections,json,time
ROOT=Path(__file__).resolve().parent
def read(p,default):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return default
def report():
 jobs=read(ROOT/'jobs.json',[]);old=read(ROOT/'history/old-queue-state.json',{}).get('rows',{})
 new=read(ROOT/'queue-state.json',{}).get('rows',{});groups={}
 for benchmark in ['osworld','webarena_verified']:
  pairs=[]
  for i,j in enumerate(jobs):
   if j['benchmark']!=benchmark:continue
   a=old.get(str(i),{});b=new.get(str(i),{});result=read(Path(b['result']),{}) if b.get('result') else {}
   pairs.append(dict(job=i,task=j['task'],old_stage=a.get('stage'),old_score=a.get('score'),
     new_stage=b.get('stage','pending'),new_score=b.get('score'),
     model_requests=result.get('model_requests'),executed_batches=result.get('executed_batches'),
     accounted_cny=result.get('total_accounted_cny',result.get('accounted_cny')),
     wall_seconds=result.get('wall_seconds')))
  paired=[p for p in pairs if p['old_stage']=='scored' and p['new_stage']=='scored']
  groups[benchmark]=dict(planned=len(pairs),stages=dict(collections.Counter(p['new_stage'] for p in pairs)),
    passed=sum(p['new_stage']=='scored' and (p['new_score'] or 0)>=1 for p in pairs),
    matched_scored=len(paired),new_only_pass=sum((p['new_score'] or 0)>=1 and (p['old_score'] or 0)<1 for p in paired),
    old_only_pass=sum((p['old_score'] or 0)>=1 and (p['new_score'] or 0)<1 for p in paired),pairs=pairs)
 return dict(time=time.time(),groups=groups,historical_comparison=True,live_model_calls=0,
   caveat='Partial results are interim. Old tasks with engineering failures and four old 16-CNY tasks must be distinguished.')
if __name__=='__main__':print(json.dumps(report(),ensure_ascii=False,indent=2))
