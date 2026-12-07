from pathlib import Path
import subprocess,sys,json
R=Path(__file__).parent;mode=sys.argv[1];assert mode in ('validate','live','repeat')
rows=[]
for n,case in enumerate(sorted((R/'fixtures').iterdir())):
 for arm in (('A','B') if n==0 else ('B','A')):
  remaining=2-sum(row['spent_cny'] for row in rows)
  p=subprocess.run([sys.executable,str(R/'worker.py'),arm,case.name,mode,str(remaining)],capture_output=True,text=True)
  (R/(mode+'-'+case.name+'-'+arm+'.log')).write_text(p.stdout+p.stderr)
  out=R/mode/case.name/arm/'result.json'
  if not out.exists():raise RuntimeError(p.stderr[-1500:])
  row=json.loads(out.read_text());rows.append(row)
  print(json.dumps({k:row.get(k) for k in ('case','arm','status','calls','spent_cny','ledger_closed')}),flush=True)
  assert row['ledger_closed'] and row['status'] not in ('engineering_error','transport_or_budget_interruption'),row.get('error')
  assert sum(r['spent_cny'] for r in rows)<=2
(R/(mode+'-summary.json')).write_text(json.dumps(rows,indent=2))
