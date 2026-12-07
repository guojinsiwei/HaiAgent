"""Compare currently valid scored THLD tasks against their exact historical HLD trials."""
from pathlib import Path
import base64,json,subprocess,time
R=Path(__file__).resolve().parent
LOCAL_READY=R.parent/'ready.json'
REMOTE=Path('/mnt/data3/surf3/thld-tb2-full89-20261127')
def ssh(host,code,*,key=None,timeout=240):
    encoded=base64.b64encode(code.encode()).decode()
    args=['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','IPQoS=none']
    if key:args+=['-i',key]
    return subprocess.check_output(args+[host,'python3 -c "import base64;exec(base64.b64decode(\''+encoded+'\'))"'],text=True,timeout=timeout)
surf=r'''
from pathlib import Path
import json
r=Path('/mnt/data3/surf3/thld-tb2-full89-20261127');out=[]
for p in (r/'state').glob('*.json'):
 d=json.loads(p.read_text())
 if d.get('phase')!='finished' or d.get('engineering_failure') or 'reward' not in d:continue
 trial=Path(d['trial']);result=json.loads((trial/'agent/thld/result.json').read_text());usage=result['usage']
 out.append(dict(task=d['task'],reward=float(d['reward']),tokens=sum(x.get('tokens',0) for x in usage['records']),requests=usage['requests'],tools=usage['tools'],unknown=usage['unknown']))
print(json.dumps(out))
'''
thld=json.loads(ssh('surf3-new',surf))
ready=json.loads(LOCAL_READY.read_text());specs={s['task']:s for s in ready['tasks']}
rows=[dict(task=x['task'],trial=str(Path(specs[x['task']]['image_check']).parent.parent).replace('\\','/')) for x in thld]
old='''
from pathlib import Path
import json,os
rows=ROWS
out=[]
def read(p):
 with open(p,opener=lambda path,flags:os.open(path,flags|os.O_NOATIME)) as f:return f.read()
for row in rows:
 trial=Path(row['trial']);usage=json.loads(read(trial/'agent/live/shared-state.json'))
 tokens=sum(usage.get(k,0) for k in ('inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens'))
 out.append(dict(task=row['task'],reward=float(read(trial/'verifier/reward.txt').strip()),tokens=tokens,responses=usage.get('requests',0),unknown=usage.get('unknownUsageRequests',0),usage=usage))
print(json.dumps(out))
'''.replace('ROWS',repr(rows))
hld=json.loads(ssh('lizh639@172.16.108.236',old,key='C:/Users/54177/.ssh/cubestudio_notebook',timeout=600))
h={x['task']:x for x in hld};comparison=[]
for t in thld:
    old=h[t['task']];comparison.append(dict(task=t['task'],hld_reward=old['reward'],thld_reward=t['reward'],hld_tokens=old['tokens'],thld_tokens=t['tokens'],token_ratio=(t['tokens']/old['tokens'] if old['tokens'] else None),hld_responses=old['responses'],thld_requests=t['requests'],hld_unknown=old['unknown'],thld_unknown=t['unknown']))
known=[x for x in comparison if x['hld_tokens']>0]
both_pass=[x for x in comparison if x['hld_reward']==x['thld_reward']==1]
regressions=[x['task'] for x in comparison if x['hld_reward']==1 and x['thld_reward']==0]
improvements=[x['task'] for x in comparison if x['hld_reward']==0 and x['thld_reward']==1]
summary=dict(time=time.time(),tasks=len(comparison),hld_passed=sum(x['hld_reward']==1 for x in comparison),thld_passed=sum(x['thld_reward']==1 for x in comparison),success_rate_delta=(sum(x['thld_reward']==1 for x in comparison)-sum(x['hld_reward']==1 for x in comparison))/len(comparison),hld_tokens=sum(x['hld_tokens'] for x in known),thld_tokens=sum(x['thld_tokens'] for x in known),aggregate_token_ratio=(sum(x['thld_tokens'] for x in known)/sum(x['hld_tokens'] for x in known) if known else None),paired_token_tasks=len(known),both_pass_tasks=[x['task'] for x in both_pass],both_pass_hld_tokens=sum(x['hld_tokens'] for x in both_pass),both_pass_thld_tokens=sum(x['thld_tokens'] for x in both_pass),both_pass_token_ratio=(sum(x['thld_tokens'] for x in both_pass)/sum(x['hld_tokens'] for x in both_pass) if both_pass else None),regressions=regressions,improvements=improvements,comparison=comparison)
(R/'HLD-THLD-CURRENT-COMPARISON.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary))
