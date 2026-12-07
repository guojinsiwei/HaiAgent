import pathlib,sys,json,subprocess
R=pathlib.Path(__file__).parent;mode=sys.argv[1];assert mode in ['validate','live']
cases=['webarena_verified-539-0259b9-72-solver-55','webarena_verified-668-03e75c-70-solver-44']
records=[]
for idx,case in enumerate(cases):
 for arm in (['A','B'] if idx==0 else ['B','A']):
  prior=[json.loads(p.read_text()) for p in (R/'live').glob('*/*/result.json')]
  assert all(x['ledger_closed'] for x in prior)
  assert sum(x['calls'] for x in prior)+2<=8
  remaining=6-sum(x['spent_cny'] for x in prior);assert remaining>=0.5
  existing=R/mode/case/arm/'result.json'
  if existing.exists():
   assert mode=='validate';v=json.loads(existing.read_text())
  else:
   p=subprocess.run([sys.executable,str(R/'worker.py'),arm,case,mode,str(min(2,remaining))],capture_output=True,text=True,timeout=1200)
   (R/(mode+'-'+case+'-'+arm+'.log')).write_text(p.stdout+p.stderr)
   assert p.returncode==0 and existing.exists(),p.stderr[-500:]
   v=json.loads(existing.read_text())
  records.append(v);print(json.dumps({k:v[k] for k in ['case','arm','mode','status','calls','spent_cny','ledger_closed']}),flush=True)
  assert v['ledger_closed'] and v['status'] not in ['engineering_error','transport_or_budget_interruption']
 if mode=='live':
  pair={v['arm']:v for v in records if v['case']==case}
  if pair['A'].get('evaluation',{}).get('production_gate_passed') is True and pair['B'].get('evaluation',{}).get('production_gate_passed') is False:break
(R/(mode+'-summary.json')).write_text(json.dumps({'records':records,'calls':sum(v['calls'] for v in records),'cost_cny':sum(v['spent_cny'] for v in records),'all_ledgers_closed':all(v['ledger_closed'] for v in records)},indent=2))
