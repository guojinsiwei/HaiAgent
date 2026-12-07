from pathlib import Path
import json,collections
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
paths=[ROOT/s for s in (OUT/'all_candidates.txt').read_text(encoding='utf-8-sig').splitlines()]
nodes=[];files=[];errors=[]
def walk(x,pointer='',ancestry=None):
    ancestry=ancestry or {}
    if isinstance(x,dict):
        meta={k:v for k,v in x.items() if k in ['task','task_id','instance_id','job','trial_name','method','model','model_name','model_name_or_path','provider','base_url','api_base','run_id','started','ended','started_at','finished_at','start_time','end_time','backend','mock','dry_run'] and isinstance(v,(str,int,float,bool))}
        a={**ancestry,**meta}
        keys=[k for k,v in x.items() if ('token' in k.lower() and isinstance(v,(int,float)))]
        if keys:
            nodes.append(dict(file=str(path.relative_to(ROOT)),pointer=pointer,meta=a,values={k:x[k] for k in keys},keys=list(x.keys())))
        for k,v in x.items():
            if isinstance(v,(dict,list)):walk(v,pointer+'/'+str(k),a)
    elif isinstance(x,list):
        for i,v in enumerate(x):walk(v,pointer+'/'+str(i),ancestry)
for path in paths:
    if path.suffix!='.json':continue
    try:
        if path.stat().st_size>40_000_000:continue
        x=json.loads(path.read_text(encoding='utf-8-sig'))
        n=len(nodes);walk(x)
        if len(nodes)>n:files.append(dict(file=str(path.relative_to(ROOT)),nodes=len(nodes)-n,keys=list(x)[:35] if isinstance(x,dict) else ['LIST',len(x)]))
    except Exception as e:errors.append((str(path.relative_to(ROOT)),str(e)[:100]))
(OUT/'all_usage_nodes.json').write_text(json.dumps(nodes,ensure_ascii=False,indent=2),encoding='utf8')
(OUT/'all_usage_files.json').write_text(json.dumps(files,ensure_ascii=False,indent=2),encoding='utf8')
groups=collections.defaultdict(list)
for x in files:
    s=Path(x['file']).parts;group='/'.join(s[:2]);groups[group].append(x)
print('usage nodes',len(nodes),'files',len(files),'errors',len(errors))
for g,v in sorted(groups.items()):print(g,len(v),str(v[0])[:220])
(OUT/'index_errors.json').write_text(json.dumps(errors,ensure_ascii=False,indent=2),encoding='utf8')
