from pathlib import Path
import json,sqlite3
R=Path(__file__).resolve().parent
s=json.loads((R/'workflow-evaluation-r8/worker/background-state.json').read_bytes())
j=next(j for j in s['jobs'].values() if j['candidate_id']=='bb9eb6bf6478107a4a488c669a69f5a140ac3639e13d733e159a13ad399d59e4')
for a in j['attempts']:
    d=Path(a['output_dir']);print(json.dumps({'case':a['case_id'],'arm':a['arm'],'cost':a.get('cost_cny'),
        'local':json.loads((d/'local-result.json').read_bytes()) if (d/'local-result.json').exists() else None},ensure_ascii=False))
    if a['case_id']=='monitor-handoff-F3' and (d/'final-controller.json').exists():
        state=json.loads((d/'final-controller.json').read_bytes());print(json.dumps({'arm':a['arm'],'feedback':state.get('feedback',[])[-2:],'activeRoleErrors':state.get('activeRoleErrors')},ensure_ascii=False))
        if a['arm']=='candidate' and (d/'model-responses.jsonl').exists():
            for line in (d/'model-responses.jsonl').read_text().splitlines():
                row=json.loads(line);print(json.dumps({'response_role':row.get('role'),'choices':row.get('choices')},ensure_ascii=False))
with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as db:
    print(json.dumps({'budget':list(db.execute('select status,count(*),sum(charge) from calls group by status'))}))
print(json.dumps({'status':j['status'],'reason':j.get('reason')}))
