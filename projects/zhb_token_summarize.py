import json
from pathlib import Path
data={};learning={}
for s in Path('projects/zhb-token-audit-20261112.txt').read_text(encoding='utf-8-sig').splitlines():
 if s.startswith(('ROWS ','LEARNING ','ROLES ')):
  kind,name,raw=s.split(' ',2)
  if kind=='ROWS':data[name]=json.loads(raw)
  elif kind=='LEARNING':learning[name]=json.loads(raw)
  else:print(kind,name,raw)
def valid(rs):return [x for x in rs if isinstance(x['result'].get('official_score'),(float,int))]
def stat(rs):
 n=len(rs);s=sum(x['result'].get('official_score')==1 for x in rs);i=sum(x['input'] for x in rs);o=sum(x['output'] for x in rs)
 return dict(n=n,success=s,input=i,output=o,total=i+o,tokens_per_task=(i+o)/n if n else None,tokens_per_success=(i+o)/s if s else None,calls=sum(x['settled_calls'] for x in rs),cost=sum(x['result'].get('actual_cost_cny',0) for x in rs),actions=sum(x['result'].get('gui_actions',0) for x in rs))
for name,rs in data.items():
 print('VALID',name,stat(valid(rs)));print('ALL',name,stat(rs));print('LEARN_TOTAL',name,{'input':sum(x['input'] for x in learning[name]),'output':sum(x['output'] for x in learning[name]),'calls':sum(x['calls'] for x in learning[name])})
newname=next(iter(data));new={x['task']:x for x in valid(data[newname])}
for name,rs in list(data.items())[1:]:
 old={x['task']:x for x in valid(rs)};common=set(new)&set(old);print('PAIRED',name,'hashdiff',sum(new[k]['result'].get('task_sha256')!=old[k]['result'].get('task_sha256') for k in common));print('NEW',stat([new[k] for k in common]));print('OLD',stat([old[k] for k in common]))
