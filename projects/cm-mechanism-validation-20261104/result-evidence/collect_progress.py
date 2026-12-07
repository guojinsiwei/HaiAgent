"""Read-only live accounting summary; never sends model requests."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
import json,sqlite3,os
r=Path(__file__).resolve().parent
read=lambda p:json.loads(p.read_bytes()) if p.exists() else None
progress=read(r/'live-progress.json') or {}
pid=read(r/'launch.json');running=False
if pid:
    try:os.kill(pid['pid'],0);running=True
    except ProcessLookupError:pass
summary={'checked_at':datetime.now(timezone(timedelta(hours=8))).isoformat(),'running':running,
         'status':progress.get('status'),'current':progress.get('current'),'budget_cny':3,'completed':[],'budget':[]}
for row in progress.get('completed',[]):
    v=row['result'];summary['completed'].append({**{k:row[k] for k in ['case','repeat','arm']},
        **{k:v.get(k) for k in ['status','actual_model_calls','accounted_cny','ledger_closed']}})
if (r/'budget.sqlite').exists():
    with sqlite3.connect('file:'+str(r/'budget.sqlite')+'?mode=ro',uri=True) as db:
        summary['budget']=[{'status':row[0],'calls':row[1],'charge_cny':row[2]} for row in db.execute('select status,count(*),sum(charge) from calls group by status')]
current=progress.get('current')
if current:
    p=r/'live'/current['case']/str(current['repeat'])/current['arm']/'transport-events.jsonl'
    if p.exists():
        lines=p.read_text().splitlines()
        if lines:
            event=json.loads(lines[-1]);summary['last_transport']={k:event.get(k) for k in ['phase','time','role']}
summary['settled_cny']=sum(v['charge_cny'] for v in summary['budget'] if v['status']=='settled')
summary['reserved_cny']=sum(v['charge_cny'] for v in summary['budget'] if v['status']!='settled')
(r/'live-status.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary))
