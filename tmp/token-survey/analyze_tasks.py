from pathlib import Path
import json,collections,datetime,statistics
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(__file__).resolve().parent
BASE='experiment_records/longcli-dh-raw-full20-20261004/received/'
selected=[('写时复制实验','DH',BASE+'dh--61810_cow/generation-summary.json'),('数据库项目 P1','DH',BASE+'dh--cmu15_445_p1/generation-summary.json'),('课程作业 HW08','RAW',BASE+'raw--cs61_fa24_hw08/generation-summary.json'),('Asana 数据汇总','BestFGS', 'experiment_records/spider2-dbt-smoke2-20261003/received/prediction-off--asana001/generation-summary.json'),('Scheme 解释器','DSH','experiment_records/longcli-dsh20-byte-context-repair-20261006/received/dsh--cs61_fa24_scheme/summary.json')]
records=[]
tz=datetime.timezone(datetime.timedelta(hours=8))
def dt(x):return datetime.datetime.fromtimestamp(x,tz).isoformat(timespec='seconds')
for label,method,name in selected:
    p=ROOT/name;x=json.loads(p.read_text(encoding='utf-8-sig'))
    u=x.get('model_usage') or {'all':x['usage']}
    sums={k:sum(v.get(k,0) for v in u.values()) for k in ['api_requests','api_responses','prompt_tokens','completion_tokens','total_tokens','cached_prompt_tokens','cache_miss_prompt_tokens']}
    rec=dict(label=label,method=method,task=x['task'],source=name,**sums)
    if x.get('api_attempts'):rec['api_requests']=x['api_attempts']
    audit=p.parent/'model-audit.jsonl'
    if audit.exists():
        times=[];ids=set();check=collections.Counter();roles=collections.Counter();shapes={};inputs=[];outputs=[]
        for line in audit.open(encoding='utf8'):
            if '"wire_response"' not in line and '"model_response"' not in line:continue
            y=json.loads(line)
            if y.get('event')=='wire_response':
                env=y.get('envelope',{});usage=env.get('usage',{})
                if not usage:continue
                key=env['id'];assert key not in ids;ids.add(key)
                check.update({k:usage.get(k,0) for k in ['prompt_tokens','completion_tokens','total_tokens']})
                times.append(env.get('created') or y['time']);roles[y.get('role')]+=1
                inputs.append(usage['prompt_tokens']);outputs.append(usage['completion_tokens'])
            elif y.get('event')=='model_response':
                role=y.get('role');response=y.get('response')
                if role not in shapes and isinstance(response,dict):shapes[role]=list(response)
        for k in check:assert rec[k]==check[k],(name,k,rec[k],check[k])
        rec.update(first=dt(min(times)),last=dt(max(times)),roles=dict(roles),response_fields=shapes,median_input=statistics.median(inputs),median_output=statistics.median(outputs),max_input=max(inputs),max_output=max(outputs),responses=len(ids))
        rec['recomputed_cost']=round((rec['cached_prompt_tokens']*.02+rec['cache_miss_prompt_tokens']+rec['completion_tokens']*4)/1e6,8)
    else:
        rec.update(first=dt(x['started']),last=dt(x['ended']))
    records.append(rec)
(OUT/'task_samples.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(records,ensure_ascii=False,indent=2))
