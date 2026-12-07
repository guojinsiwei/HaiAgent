from pathlib import Path
import json,collections,csv,datetime
OUT=Path(__file__).resolve().parent
rows=json.loads((OUT/'official_candidates.json').read_text(encoding='utf8'))
wire=json.loads((OUT/'wire_totals.json').read_text(encoding='utf8'))
keys={(r['task'],r['usage']['prompt_tokens'],r['usage']['completion_tokens']):r for r in rows}
best={}
for w in wire:
    run=w['header'].get('run_id') or w['source']
    if run not in best or w['usage']['total_tokens']>best[run]['usage']['total_tokens']:best[run]=w
for w in best.values():
    k=(w['task'],w['usage']['prompt_tokens'],w['usage']['completion_tokens'])
    if k in keys:
        keys[k]['wire_verified']=True
        keys[k]['wire_source']=w['source']
        keys[k]['first']=w['first'];keys[k]['last']=w['last']
        continue
    assert all('deepseek' in m.lower() for m in w['models'])
    r=dict(task=w['task'],meta=w['header'],usage=w['usage'],models=w['models'],source=w['source'],pointer='',wire_verified=True,first=w['first'],last=w['last'],copies=[{'source':w['source'],'pointer':''}])
    rows.append(r);keys[k]=r

def category(r):
    task=r['task']
    if task.startswith('61810_'):return '操作系统实验'
    if task.startswith('cmu15_445_'):return '数据库系统开发'
    if task.startswith(('cs61_','ap1400_')):return '课程编程与解释器开发'
    if task.startswith('terminal-bench/'):return '终端与系统综合任务'
    if task in ['asana001','asset001']:return '数据加工与报表汇总'
    if task in ['path','shape','dependency']:return '记忆与错误修复验证'
    if '__' in task:return '软件仓库缺陷修复'
    return '长期科研与工程任务'

groups=collections.defaultdict(list)
for r in rows:
    r['category']=category(r);groups[r['category']].append(r)
summary=[]
for k,rs in groups.items():
    tasks=sorted(set(r['task'] for r in rs));tokens=sum(r['usage']['total_tokens'] for r in rs)
    summary.append(dict(category=k,unique_tasks=len(tasks),runs=len(rs),input_tokens=sum(r['usage']['prompt_tokens'] for r in rs),output_tokens=sum(r['usage']['completion_tokens'] for r in rs),total_tokens=tokens,average_per_run=tokens/len(rs),average_per_unique_task=tokens/len(tasks),tasks=tasks))
summary.sort(key=lambda r:-r['total_tokens'])
total={'unique_tasks':len(set(r['task'] for r in rows)),'runs':len(rows),'total_tokens':sum(r['usage']['total_tokens'] for r in rows),'input_tokens':sum(r['usage']['prompt_tokens'] for r in rows),'output_tokens':sum(r['usage']['completion_tokens'] for r in rows)}
total['average_per_run']=total['total_tokens']/total['runs']
total['average_per_unique_task']=total['total_tokens']/total['unique_tasks']
assert total['total_tokens']==total['input_tokens']+total['output_tokens']
assert total['runs']==sum(s['runs'] for s in summary)
assert total['unique_tasks']==sum(s['unique_tasks'] for s in summary)
# Confirm archived SWE export copies introduce no uncounted task usage.
archive_copies=0
for a in json.loads((OUT/'archive_usage.json').read_text(encoding='utf8')):
    for r in a['data']:
        u=r.get('model_usage',{});k=(r.get('id'),u.get('prompt_tokens'),u.get('completion_tokens'))
        assert k in keys,(a['archive'],k)
        archive_copies+=1
(OUT/'official_task_runs.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
(OUT/'official_category_summary.json').write_text(json.dumps(dict(groups=summary,total=total,archive_duplicate_records=archive_copies,scope='DeepSeek official API, positive task-level reported token usage; local records checked 2026-10-22'),ensure_ascii=False,indent=2),encoding='utf8')
with (OUT/'official_task_ledger.csv').open('w',encoding='utf-8-sig',newline='') as f:
    wr=csv.writer(f);wr.writerow(['category','task','method','run_start','input_tokens','output_tokens','total_tokens','source','json_pointer','duplicate_copies'])
    for r in sorted(rows,key=lambda r:(r['category'],r['task'],r['source'])):
        wr.writerow([r['category'],r['task'],r['meta'].get('method',''),r['meta'].get('started',r['meta'].get('started_at','')),r['usage']['prompt_tokens'],r['usage']['completion_tokens'],r['usage']['total_tokens'],r['source'],r['pointer'],len(r['copies'])])
for s in summary:print({k:v for k,v in s.items() if k!='tasks'})
print('TOTAL',total,'ARCHIVE_DUPLICATES',archive_copies)
