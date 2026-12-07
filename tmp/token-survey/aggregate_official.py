from pathlib import Path
import json,re,collections,hashlib
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
files=json.loads((OUT/'all_usage_files.json').read_text(encoding='utf8'))
records=[];excluded=[];missing=[]
def allowed(f):
    parts=Path(f).parts
    if parts[0] in ['BestFGS_work','official-eval','official-submission-v3','实验日志']:return True
    if f.startswith('releases\\memory-injection-v8'):return True
    if parts[0]!='experiment_records':return False
    if parts[1]=='longcli-orthogonal-audit-20261017':return True
    ds=re.findall(r'2026\d{4}',parts[1])
    return bool(ds and ds[0]<='20261009')
META=['task','task_id','instance_id','id','job','method','model','model_name','model_name_or_path','provider','base_url','api_base','run_id','started','ended','started_at','finished_at','start_time','end_time','backend','mock','dry_run','paid','attempt','report','trace','case','memory_enabled','arm','source_campaign']
def summarize(u):
    if not isinstance(u,dict):return None
    if isinstance(u.get('prompt_tokens'),(int,float)):
        return {k:int(u.get(k,0)) for k in ['prompt_tokens','completion_tokens','cached_prompt_tokens','cache_miss_prompt_tokens','api_requests','api_responses']}
    vs=[summarize(v) for v in u.values() if isinstance(v,dict)]
    vs=[v for v in vs if v is not None]
    if vs:return {k:sum(v[k] for v in vs) for k in vs[0]}
    return None
def models(u):
    result=set()
    if isinstance(u,dict):
        result.update(u.get('response_models',[]))
        for v in u.values():
            if isinstance(v,dict):result.update(models(v))
    return sorted(result)
def visit(x,f,ptr='',meta=None):
    if not isinstance(x,(dict,list)):return
    if isinstance(x,list):
        for i,v in enumerate(x):visit(v,f,ptr+'/'+str(i),meta)
        return
    meta=dict(meta or {})
    if isinstance(x.get('job'),str) and '/' in x['job']:meta['job_path']=x['job']
    meta.update({k:v for k,v in x.items() if k in META and isinstance(v,(str,int,float,bool))})
    if isinstance(x.get('artifact'),dict) and x['artifact'].get('path'):meta['artifact_path']=x['artifact']['path']
    task=next((str(meta.get(k)) for k in ['task','task_id','instance_id','case','id'] if meta.get(k)),None)
    found=False
    for uk in ['actual_api_usage','agent_model_usage','model_usage','usage']:
        if uk not in x:continue
        u=x[uk];v=summarize(u)
        if v is None:continue
        found=True;v['total_tokens']=v['prompt_tokens']+v['completion_tokens']
        rec=dict(task=task,meta=meta.copy(),usage=v,models=models(u),source=f,pointer=ptr,usage_key=uk)
        reason=None
        if not task:reason='no_task_identity'
        elif meta.get('mock') or meta.get('dry_run') or meta.get('paid') is False:reason='mock_or_unpaid'
        elif any(z in (f+' '+str(meta.get('job',''))).lower() for z in ['keyless','acceptance','offline-demonstration','fixture','golden','feasibility','cloud-conversation']):reason='offline_fixture'
        elif rec['models'] and not all('deepseek' in m.lower() for m in rec['models']):reason='other_model'
        elif any(z in json.dumps(meta).lower() for z in ['20261012','20261013','20261014','20261015','taotoken','ctyun']):reason='third_party'
        elif not v['total_tokens']:reason='zero_usage'
        elif 'releases' in f and 'actual_api_usage'!=uk:reason='non_live_memory_fixture'
        if reason:excluded.append({**rec,'reason':reason})
        else:records.append(rec)
        break
    if task and any(k in x for k in ['model_usage','usage','api_attempts','model_calls','stop_reason']) and not found:
        missing.append(dict(task=task,meta=meta.copy(),source=f,pointer=ptr,keys=list(x)))
    for k,v in x.items():
        if k in ['actual_api_usage','agent_model_usage','model_usage','usage']:continue
        visit(v,f,ptr+'/'+str(k),meta)

for fi in files:
    f=fi['file']
    if not allowed(f):continue
    visit(json.loads((ROOT/f).read_text(encoding='utf-8-sig')),f)

# All copies of a run have the same task and full input/output counters.
# Preserve the provenance of every copy, then inspect conflicting snapshots separately.
dedup={}
for r in records:
    key=(r['task'],r['usage']['prompt_tokens'],r['usage']['completion_tokens'])
    if key in dedup:
        prev=dedup[key];prev['copies'].append(dict(source=r['source'],pointer=r['pointer'],meta=r['meta']))
        prev['models']=sorted(set(prev['models']+r['models']))
        for k,v in r['meta'].items():
            if k not in prev['meta']:prev['meta'][k]=v
    else:
        r['copies']=[dict(source=r['source'],pointer=r['pointer'],meta=r['meta'])];dedup[key]=r
rows=list(dedup.values())
(OUT/'official_candidates.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
(OUT/'official_excluded.json').write_text(json.dumps(excluded,ensure_ascii=False,indent=2),encoding='utf8')
(OUT/'official_missing.json').write_text(json.dumps(missing,ensure_ascii=False,indent=2),encoding='utf8')
print('raw_records',len(records),'exact_dedup',len(rows),'tokens',sum(r['usage']['total_tokens'] for r in rows),'excluded',collections.Counter(r['reason'] for r in excluded))
g=collections.defaultdict(list)
for r in rows:g['/'.join(Path(r['source']).parts[:2])].append(r)
for k,v in sorted(g.items()):print(k,len(v),sum(r['usage']['total_tokens'] for r in v),len(set(r['task'] for r in v)))
print('UNIQUE TASKS',sorted(set(r['task'] for r in rows)))
