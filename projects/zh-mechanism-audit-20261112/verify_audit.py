from pathlib import Path
import json,hashlib,datetime
R=Path(__file__).parent
s=json.loads((R/'analysis.json').read_text(encoding='utf8'))
d=json.loads((R/'details.json').read_text(encoding='utf8'))
m=json.loads((R/'metrics.json').read_text(encoding='utf8'))
assert sum(x['n'] for x in s.values())==358
assert sum(x['valid'] for x in s.values())==299
assert sum(x['zero'] for x in s.values())==217
assert sum(x['success'] for x in s.values())==77
for b in ['osworld_verified','webarena_verified']:
 assert set(s['A/'+b]['roles_total'])=={'solver'}
 active=s['A/'+b]['active_version'];rows=[r for r in d['A/'+b]['cases'] if r['version']==active and r['valid']]
 assert not any('main_workflow_terminal' in r['term'] for r in rows)
 if b=='webarena_verified':assert len(rows)==114 and all(r['score']==0 for r in rows)
assert d['A/osworld_verified']['skipped']['critic:contract_required']==240
assert sum(bool(x.get('evidence_ids')) for x in d['B/osworld_verified']['retrieval'])==0
assert sum(bool(x.get('evidence_ids')) for x in d['B/webarena_verified']['retrieval'])==2
proof=[json.loads(x) for x in (R/'fragment-root-proof.jsonl').read_text(encoding='utf-8-sig').splitlines()]
assert sum(len(x['directories']) for x in proof)==17
assert all(not v['searched_exists'] and v['artifacts']==0 for x in proof for v in x['directories'])
assert m['A/webarena_verified']['metrics']['assertion:agent_response_none_mismatch']==123
assert m['B/webarena_verified']['metrics']['assertion:agent_response_none_mismatch']==29
result={'checked_at':datetime.datetime.now().isoformat(),'offline_only':True,'model_calls':0,'gui_actions':0,'production_mutations':0,'status':'passed','checks':['358 terminal records / 299 valid / 77 full success / 217 zeros','A both lanes actual model roles are Solver only','A active graphs have no normal terminal among valid results','A Web active version 114 valid zeros','240 contract-required Critic skips','Planner evidence nonempty OS0 Web2','17 continuation directories all derive missing paths and contain no artifacts','Web answer absence A123 B29'],'sha256':{f:hashlib.sha256((R/f).read_bytes()).hexdigest() for f in ['evidence.json.gz','analysis.json','details.json','metrics.json','fragment-root-proof.jsonl','审计结论.txt']}}
(R/'AUDIT-VERIFY.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(result,ensure_ascii=False))
