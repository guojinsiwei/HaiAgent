import pathlib,json,hashlib,math
R=pathlib.Path(__file__).parent;D=R/'results-evidence'
manifest=json.loads((D/'archive-manifest.json').read_text())
for x in manifest:assert hashlib.sha256((D/x['path']).read_bytes()).hexdigest()==x['sha256']
for name in ['controller.mjs','worker.py','capture.py','run_tests.py','code-lock.json','selection.json','PLAN.txt','AMENDMENT-A.txt']:
 assert (D/name).read_bytes()==(R/name).read_bytes(),name
live=json.loads((D/'live-summary.json').read_text());cost=0;calls=0;responses=[]
for p in D.glob('live/*/*/cost-ledger.jsonl'):
 last={}
 for line in p.read_text().splitlines():
  row=json.loads(line);last[row['id']]=row
 assert all(x['status']=='settled' for x in last.values())
 calls+=len(last);cost+=sum(x['charge_cny'] for x in last.values())
 for line in (p.parent/'model-responses.jsonl').read_text().splitlines():
  row=json.loads(line);responses.append({'case':p.parent.parent.name,'arm':p.parent.name,'finish_reason':row['choices'][0]['finish_reason'],'usage':row['usage']})
assert calls==live['calls']==3 and math.isclose(cost,live['cost_cny']) and cost<=6
normal=[x for x in live['records'] if x['case'].startswith('webarena_verified-668')]
assert len(normal)==2 and all(x['status']=='gate_passed' and x['ledger_closed'] for x in normal)
assert normal[0]['initial_payload_sha256']==normal[1]['initial_payload_sha256']
assert normal[0]['calls']==1 and normal[1]['calls']==0
previews=[json.loads(p.read_text()) for p in D.glob('preflight/*/result.json')]
assert len(previews)==4 and sum(x['changed'] for x in previews)==1
assert all(x['images_equal'] and x['system_equal'] and x['nonintervention_equal'] and x['scheduling_equal'] for x in previews)
ordinary=json.loads((R/'ordinary-results.json').read_text())
summary={'date':'2026-11-03','runtime_sha256':ordinary['runtime_source_sha256'],
 'new_ordinary_tests':12,'new_ordinary_passed':12,'prior_ordinary_evidence_tests':171,
 'real_frozen_cases':4,'matched_prefix_requests':213,'actual_input_changes':1,
 'offline_gate_runs':8,'offline_normal_passes':2,'offline_failure_reproductions':6,
 'real_requests':calls,'settled_cost_cny':round(cost,7),'all_ledgers_closed':True,
 'normal_shared_gate_paths_passed':2,'normal_independent_generations':1,
 'changed_pair_status':'both_length_truncated; parameter-changing recovery blocked before sending; comparison inconclusive',
 'paired_repeat_performed':False,'repeat_reason':'no completed gate comparison to resolve',
 'solver_real_model_coverage':False,'gui_actions':0,'formal_changes':False,
 'verified_archive_files':len(manifest),'quality_or_cost_benefit_established':False,'responses':responses}
(R/'SUMMARY.json').write_text(json.dumps(summary,indent=2),encoding='utf-8');print(json.dumps(summary,indent=2))
