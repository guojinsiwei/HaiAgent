from pathlib import Path
import json,urllib.request,concurrent.futures
out=Path(__file__).resolve().parent
data=json.loads((out/'official_category_summary.json').read_text(encoding='utf8'))
tasks=next(g['tasks'] for g in data['groups'] if g['category']=='终端与系统综合任务')
def fetch(task):
    name=task.split('/')[-1]
    url=f'https://raw.githubusercontent.com/harbor-framework/terminal-bench-2/main/{name}/instruction.md'
    try:
        with urllib.request.urlopen(url,timeout=15) as r:text=r.read().decode('utf8')
        return task,dict(url=url,instruction=text)
    except Exception as e:return task,dict(url=url,error=str(e))
with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:rows=dict(pool.map(fetch,tasks))
(out/'terminal_instructions.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
for task,row in rows.items():
    print(task,row.get('error') or row['instruction'].replace('\n',' ')[:850])
