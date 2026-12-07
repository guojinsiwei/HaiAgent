"""Only a predefined paired repeat for gate disagreement; never reset totals."""
import pathlib,json,subprocess,sys
R=pathlib.Path(__file__).parent
def all_results():
 rows=[]
 for phase in ['live','repeat']:
  for ledger in (R/phase).glob('*/*/cost-ledger.jsonl'):
   assert (ledger.parent/'result.json').exists(),'unclosed worker result; do not append calls'
  for p in (R/phase).glob('*/*/result.json'):
   v=json.loads(p.read_text());assert v['ledger_closed'],'unknown accounting; do not append calls';rows.append(v)
 return rows
case='visualwebarena-reddit-132-14703c-52'
a=json.loads((R/'live'/case/'A/result.json').read_text());b=json.loads((R/'live'/case/'B/result.json').read_text())
if any(x['status'] not in ['gate_passed','protocol_unresolved'] for x in [a,b]):
 print(json.dumps({'repeat':False,'reason':'incomplete gate comparison; transport/model-setting boundary is inconclusive, not a gate failure'}));sys.exit(0)
if (a['status']=='gate_passed')==(b['status']=='gate_passed'):
 print(json.dumps({'repeat':False,'reason':'no gate disagreement'}));sys.exit(0)
rows=all_results();remaining=6-sum(v['spent_cny'] for v in rows)
assert sum(v['calls'] for v in rows)+4<=16 and remaining>=2,'insufficient bounded repeat allocation'
for arm in ['A','B']:
 rows=all_results();limit=min(2,(6-sum(v['spent_cny'] for v in rows))/2)
 p=subprocess.run([sys.executable,str(R/'worker.py'),arm,case,'repeat',str(limit)],capture_output=True,text=True,timeout=1200)
 (R/('repeat-'+arm+'.log')).write_text(p.stdout+p.stderr);assert p.returncode==0,p.stderr[-500:]
 print(p.stdout,flush=True);all_results()
