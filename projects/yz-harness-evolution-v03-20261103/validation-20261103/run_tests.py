import json,subprocess,sys,pathlib,time
R=pathlib.Path(__file__).parent;phase=sys.argv[1];records=[]
selection=json.loads((R/'selection.json').read_text())
def run(arm,case,mode,limit):
 p=subprocess.run([sys.executable,str(R/'worker.py'),arm,case,mode,str(limit)],capture_output=True,text=True,timeout=1200)
 (R/(mode+'-'+case+'-'+arm+'.log')).write_text(p.stdout+p.stderr)
 file=R/mode/case/arm/'result.json'
 if p.returncode or not file.exists():raise RuntimeError('worker failure: '+case+' '+arm+' '+p.stderr[-500:])
 v=json.loads(file.read_text());records.append(v);print(json.dumps(v),flush=True);return v
if phase=='validate':
 for meta in selection:
  for arm in ['A','B']:run(arm,meta['id'],'validate',3)
else:
 # Prioritized changing development case, then same-input normal control.
 cases=['visualwebarena-reddit-132-14703c-52','webarena_verified-668-03e75c-70']
 for case in cases:
  for arm in (['A','B'] if case==cases[0] else ['A']):
   if sum(x['calls'] for x in records)+2>16:break
   remaining=6-sum(x['spent_cny'] for x in records)
   if remaining<0.5:break
   v=run(arm,case,'live',min(3,remaining))
   if not v['ledger_closed'] or v['status'] in ['engineering_error','transport_or_budget_interruption']:raise RuntimeError('stop: accounting or execution boundary')
  if case==cases[1] and records[-1]['status']=='gate_passed':run('B',case,'shared',0)
(R/(phase+'-summary.json')).write_text(json.dumps({'records':records,'calls':sum(x['calls'] for x in records),'cost_cny':sum(x['spent_cny'] for x in records),'all_ledgers_closed':all(x['ledger_closed'] for x in records)},indent=2))
