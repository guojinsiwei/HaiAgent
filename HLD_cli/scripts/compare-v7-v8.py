"""Read-only, matched-task comparison of historical V7 and frozen V8."""
from pathlib import Path
import base64,json,subprocess
work=Path(__file__).resolve().parents[2]
audit=json.loads((work/'reports/hld-recuris-interaction-audit-20261022/audit.json').read_text())
names=['gcode-to-text','distribution-search','fix-git','feal-differential-cryptanalysis','db-wal-recovery','extract-moves-from-video','train-fasttext','make-doom-for-mips']
history=[r for r in audit['tb89_records'] if r['arm']=='hld' and r['task'] in names]
code=r'''
from pathlib import Path
import json,sys
history=json.load(sys.stdin);home=Path('/mnt/sdb/home/lizh639')
keys=['inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens']
def usage(u):
 assert isinstance(u,dict)
 return {**{k:u.get(k,0) for k in keys},'tokens':sum(u.get(k,0) for k in keys),'requests':u.get('requests',0),'tools':u.get('tools',0),'unknown':u.get('unknownUsageRequests',0)}
out=[]
for old in history:
 name=old['task'];old_live=Path(old['live']);old_trial=old_live.parent.parent
 p=old_live/'shared-state.json'
 if p.exists():v7=usage(json.loads(p.read_text()))
 else:v7={'missing':True,'files':[x.name for x in old_live.iterdir()]}
 v7.update(reward=old['score'],trial=str(old_trial))
 root=home/('tb2-hld-v8-random5-20261201-r1' if name in ['gcode-to-text','distribution-search','fix-git'] else 'tb2-hld-v8-recovery5-20261201')
 row=next(r for r in json.loads((root/'health.json').read_text())['rows'] if r['task']==name)
 result=row['result'];v8=usage(result['usage']);v8.update(reward=result.get('reward'),trial=result['trial'],budget_stop=result.get('budget_stop'),timed_out=result.get('timed_out'))
 out.append({'task':name,'v7':v7,'v8':v8})
print(json.dumps({'pairs':out,'definition':'inputTokens + outputTokens + cacheReadTokens + cacheWriteTokens; all model roles; known usage only; latest selected attempt per task, excluding previous failed attempts'}))
'''
cmd="python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(code.encode()).decode()+"'))\""
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],input=json.dumps(history),capture_output=True,text=True,timeout=90)
if r.returncode:raise RuntimeError(r.stderr[-2000:])
d=json.loads(r.stdout)
for p in d['pairs']:
 if not p['v7'].get('missing'):p['change_pct']=round((p['v8']['tokens']/p['v7']['tokens']-1)*100,2)
def summary(pairs):
 result={'n':len(pairs)}
 for arm in ['v7','v8']:
  rows=[p[arm] for p in pairs]
  result[arm]={k:sum(r[k] for r in rows) for k in ['tokens','requests','tools','unknown']}
  result[arm]['successes']=sum(r['reward']==1 for r in rows)
  result[arm]['tokens_per_success']=result[arm]['tokens']/result[arm]['successes'] if result[arm]['successes'] else None
 result['token_change_pct']=(result['v8']['tokens']/result['v7']['tokens']-1)*100
 return result
if all(not p['v7'].get('missing') for p in d['pairs']):
 d['all8']=summary(d['pairs'])
 d['scored7']=summary([p for p in d['pairs'] if p['v8']['reward'] is not None])
 d['both_successful']=summary([p for p in d['pairs'] if p['v7']['reward']==1 and p['v8']['reward']==1])
out=work/'HLD_cli/verification/v7-v8-matched8-20261202.json';out.write_text(json.dumps(d,indent=2),encoding='utf-8')
print(json.dumps(d,indent=2))
