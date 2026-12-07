"""Native frozen-entry retrieval audit. No model, action, or future observation is used."""
from pathlib import Path
import collections
import hashlib
import json
import subprocess
import sys
import unicodedata

ROOT = Path(__file__).resolve().parent
CM = ROOT.parent / 'yz-harness-evolution-v06-20261103'
FIXTURES = ROOT.parent / 'yz-harness-evolution-v02-20261103/real-test-20261103/fixtures'
sys.path.insert(0, str(CM / 'yz_source'))
from python.evaluation_runner import FrozenBridge, local_request, check_request_equivalence

def sha(value):
    return hashlib.sha256(value).hexdigest()

def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()

def query_for(state):
    active = next((r for r in state['planner']['routes'] if r['id'] == state['planner']['active']), None)
    semantic = state['semanticTrace'].get('current')
    semantic_query = ' '.join([semantic.get('app') or '', semantic.get('surface') or '', *semantic['visible_facts']]) if semantic and semantic.get('frame_id') == state['current'] else ''
    route_query = ' '.join(str(active[k]) for k in ('hypothesis', 'mechanism', 'target') if active and active.get(k))
    return ' '.join(x for x in (route_query, semantic_query) if x) or state['instruction']

def norm(value):
    return unicodedata.normalize('NFKC', value).lower()

store = json.loads((ROOT / 'experience-store-snapshot.json').read_bytes())
candidate, = [v for v in store['versions'].values() if v['parent'] and not v['quarantined']]
baseline = store['versions'][candidate['parent']]
lock = json.loads(subprocess.check_output(['node', str(CM/'cli.mjs'), 'lock'], text=True, encoding='utf-8'))
assert lock['sha256'] == store['runtime_sha256']
results = []
excluded = []
for fixture in sorted(FIXTURES.iterdir()):
    freeze = json.loads((fixture/'freeze.json').read_bytes())
    if freeze['role'] not in ('planner', 'monitor') or freeze['stage'] is not None:
        excluded.append({'fixture':fixture.name,'original_role':freeze['role'],'original_stage':freeze['stage']})
        continue
    state = json.loads((fixture/'controller.json').read_bytes())
    assert not state.get('halted')
    for name, expected in freeze['files'].items():
        assert sha((fixture/name).read_bytes()) == expected, (fixture.name, name)
    cfg = json.loads((fixture/'config.json').read_bytes())
    agent = json.loads((fixture/'agent-state.json').read_bytes())
    original = json.loads((fixture/'payload.json').read_bytes())
    trace = state.get('semanticTrace', {})
    pending = [e for e in state['transitions'] if int(e['id'][1:]) > trace.get('lastEvidenceNumber',0)]
    fresh = (trace.get('current') or {}).get('frame_id') == state['current']
    failed_here = state.get('lastConverterAttemptFrame') == state['current'] and state.get('activeRoleErrors',{}).get('converter')
    boundary_ready = freeze['role'] != 'planner' or not state['current'] or (fresh and not pending) or bool(failed_here)
    row = {'fixture':fixture.name,'task_id':state['taskId'],'role':freeze['role'],
           'original_rejected':freeze['rejected'],'original_kind':freeze['kind'],
           'source_directory':str(fixture),'freeze_sha256':sha((fixture/'freeze.json').read_bytes()),
           'current_frame':state['current'],'original_request_id':freeze['request_id'],
           'boundary_ready_without_additional_role_call':boundary_ready,'arms':{}}
    payloads = {}
    for label, version in [('baseline',baseline),('candidate',candidate)]:
        request = {'node':'node','case':{'task_id':state['taskId']},
                   'version':{k:version[k] for k in ('id','policy_id','experiences')},'runtime_sha256':lock['sha256']}
        bridge = FrozenBridge(request, fixture)
        try:
            context, payload = local_request(bridge.call('context',role=freeze['role']),cfg,freeze['role'],agent.get('observation_sync'))
            post = bridge.call('snapshot')
            query = query_for(post)
            arm = {'experience_count':len(context['payload'].get('collaboration',{}).get('experiences',[])),
                   'experience_ids':[e['id'] for e in context['payload'].get('collaboration',{}).get('experiences',[])],
                   'incoming_handoff_count':len(context['payload'].get('collaboration',{}).get('incoming_handoffs',[])),
                   'request_sha256':sha(encode(payload)),'retrieval_query':query,
                   'retrieval_query_sha256':sha(query.encode()),
                   'matched_signals':{e['id']:[s for s in e['signals'] if norm(s) in norm(query)] for e in version['experiences']}}
            try:
                arm['request_equivalence'] = check_request_equivalence(original,payload,bridge.intervention_system_suffix)
            except ValueError as error:
                arm['request_equivalence'] = {'matched':False,'reason':str(error)}
            row['arms'][label] = arm
            payloads[label] = payload
        finally:
            bridge.close()
    row['model_input_changed'] = payloads['baseline'] != payloads['candidate']
    row['collaboration_input_changed'] = (row['arms']['candidate']['experience_count'] > 0 or row['arms']['candidate']['incoming_handoff_count'] > 0)
    row['query_equal_between_arms'] = row['arms']['baseline']['retrieval_query'] == row['arms']['candidate']['retrieval_query']
    results.append(row)
    print(json.dumps({'fixture':fixture.name,'role':freeze['role'],'count':row['arms']['candidate']['experience_count'],
                      'equivalent':all(a['request_equivalence']['matched'] for a in row['arms'].values()),
                      'input_changed':row['model_input_changed']},ensure_ascii=False),flush=True)

result = {'schema_version':1,'runtime_sha256':lock['sha256'],
          'registry_snapshot_sha256':sha((ROOT/'experience-store-snapshot.json').read_bytes()),
          'candidate_id':candidate['id'],'candidate_policy_id':candidate['policy_id'],
          'candidate_experiences':[{'id':e['id'],'signals':e['signals']} for e in candidate['experiences']],
          'query_rule':'current active route hypothesis/mechanism/target plus current-frame semantic app/surface/visible_facts; fallback to instruction only if both are empty',
          'retrieval_rule':'NFKC lowercase complete phrase substring inclusion; score > 0; top 3 whole records capped at 6000 chars',
          'summary':{'frozen_inputs_total':len(results)+len(excluded),'supported_original_entries':len(results),
                     'supported_roles':dict(collections.Counter(r['role'] for r in results)),
                     'entries_with_retrieved_experience':sum(r['arms']['candidate']['experience_count']>0 for r in results),
                     'entries_with_any_model_input_change':sum(r['model_input_changed'] for r in results),
                     'both_arms_nonintervention_equivalent':sum(all(a['request_equivalence']['matched'] for a in r['arms'].values()) for r in results),
                     'boundary_ready':sum(r['boundary_ready_without_additional_role_call'] for r in results)},
          'model_calls':0,'gui_actions':0,'future_observations_used':0,'signals_modified':False,
          'cases':results,'excluded_unsupported_original_roles':excluded}
(ROOT/'coverage-live-candidate.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(result['summary'],ensure_ascii=False),flush=True)
