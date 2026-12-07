"""Measure frozen Solver pairs after download; never invokes a model or GUI.

Run only after download_results.py has completed. All arithmetic comes from raw
responses, transport events and final per-id accounting, not reported scores.
"""
from __future__ import annotations
import collections,hashlib,json,math,pathlib

R=pathlib.Path(__file__).resolve().parent
PROJECT=R.parent
D=R/'results-evidence'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def lines(p):return [json.loads(x) for x in p.read_text(encoding='utf-8').splitlines()] if p.exists() else []
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def canonical(value):return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'))
def pct(a,b):return None if a==0 else 100*(b-a)/a
def text_chars(payload):
    return sum(len(m['content']) if isinstance(m.get('content'),str) else
               sum(len(x.get('text','')) for x in m.get('content',[]) if x.get('type')=='text')
               for m in payload['messages'])
def image_urls(payload):
    return [x['image_url']['url'] for m in payload['messages'] if isinstance(m.get('content'),list)
            for x in m['content'] if x.get('type')=='image_url']
def records_diff(xs,ys):
    ca=collections.Counter(canonical(x) for x in xs);cb=collections.Counter(canonical(x) for x in ys)
    same_multiset=ca==cb
    return {'A_count':len(xs),'B_count':len(ys),'whole_record_multisets_equal':same_multiset,
            'added_whole_records':[json.loads(x) for x,n in (cb-ca).items() for _ in range(n)],
            'removed_whole_records':[json.loads(x) for x,n in (ca-cb).items() for _ in range(n)],
            'B_from_A_zero_based':([next(i for i,x in enumerate(xs) if x==y) for y in ys] if same_multiset else None),
            'order_changed':same_multiset and xs!=ys}
def paths_changed(a,b,prefix=''):
    if type(a)!=type(b):return [prefix]
    if isinstance(a,dict):
        return [prefix+'/'+k for k in a.keys()^b.keys()]+sum(
            (paths_changed(a[k],b[k],prefix+'/'+k) for k in a.keys()&b.keys()),[])
    # Arrays are retained as semantic units, not treated as new/removed objects
    # merely because their order changes.
    if isinstance(a,list):return [] if a==b else [prefix]
    return [] if a==b else [prefix]

def verify_inputs():
    assert D.exists(),'download results-evidence before running this script'
    manifest=read(D/'archive-manifest.json')
    for x in manifest:assert sha(D/x['path'])==x['sha256'],'archive drift: '+x['path']
    harness={}
    for name in ['worker.py','controller.mjs','native_gate.py','run_pairs.py','scan.py','PLAN.txt']:
        assert (D/name).exists() and (R/name).exists(),'missing harness: '+name
        same=(D/name).read_bytes()==(R/name).read_bytes()
        assert same,'executed/local harness differ: '+name
        harness[name]=sha(D/name)
    # Locks transported to the worker are checked against their untouched local
    # reference trees, independently of archive checksums.
    code_lock=read(D/'code-lock.json')
    roots={'A':PROJECT.parent/'yz-harness-evolution-v02-20261103/real-test-20261103/baseline-evidence/baseline/yz_source',
           'B':PROJECT/'yz_source'}
    for arm,files in code_lock.items():
        for name,h in files.items():assert sha(roots[arm]/name)==h,arm+' source drift: '+name
    release=read(PROJECT/'artifacts/release-lock.json')
    for x in release['files']:assert sha(PROJECT/'yz_source'/x['path'])==x['sha256']
    fixtures=[]
    for p in (D/'fixtures').glob('*/freeze.json'):
        frozen=read(p)
        for name,h in frozen['files'].items():assert sha(p.parent/name)==h,'frozen input drift: '+str(p.parent/name)
        fixtures.append({'case':p.parent.name,'split':frozen.get('split'),
                         'source_task':frozen.get('task'),'role':frozen.get('role'),
                         'request_id':frozen.get('request_id'),'learner_revision':frozen.get('learner_revision'),
                         'freeze_sha256':sha(p)})
    return {'archive_files_verified':len(manifest),'harness_sha256':harness,
            'both_runtime_code_locks_verified':True,'runtime_sha256':release['sha256'],
            'fixtures':fixtures}

def measure_arm(folder):
    report=read(folder/'result.json')
    final={}
    for x in lines(folder/'cost-ledger.jsonl'):final[x['id']]=x
    assert all(x['status'] in ('settled','not_sent') for x in final.values()),'unknown/reserved accounting: '+str(folder)
    assert report['ledger_closed'] is True
    assert len(final)==report['calls'],'metered call count mismatch: '+str(folder)
    cost=sum(x.get('charge_cny',0) for x in final.values())
    assert math.isclose(cost,report['spent_cny'],abs_tol=1e-9),'cost mismatch: '+str(folder)
    events=lines(folder/'transport-events.jsonl')
    raw_responses=lines(folder/'model-responses.jsonl')
    requests=lines(folder/'model-requests.jsonl')
    responses=[]
    for v in raw_responses:
        choice=v['choices'][0];u=v['usage'];msg=choice['message']
        matched=[x for x in events if x['phase']=='request_settled' and x['call_id']==v['id']]
        assert len(matched)==1,'missing/duplicate transport settlement'
        e=matched[0];charged=final[v['id']]
        assert charged['status']=='settled'
        assert math.isclose(e['detail']['charge_cny'],charged['charge_cny'],abs_tol=1e-9)
        reasoning=u.get('completion_tokens_details',{}).get('reasoning_tokens')
        responses.append({'call_id':v['id'],'finish_reason':choice.get('finish_reason'),
             'complete':choice.get('finish_reason')=='stop','prompt_tokens':u['prompt_tokens'],
             'completion_tokens':u['completion_tokens'],'reasoning_tokens':reasoning,
             'non_reasoning_tokens_derived':None if reasoning is None else u['completion_tokens']-reasoning,
             'cached_prompt_tokens':u.get('prompt_tokens_details',{}).get('cached_tokens',0),
             'visible_content_unicode_codepoints':len(msg.get('content') or ''),
             'transport_elapsed_seconds':e['detail']['elapsed_seconds'],
             'settled_ledger_cost_cny':charged['charge_cny'],
             'response_content_sha256':hashlib.sha256((msg.get('content') or '').encode()).hexdigest()})
    # Do not silently omit a charged call lacking a response from cost/time sums.
    settled_ids={k for k,v in final.items() if v['status']=='settled'}
    assert settled_ids=={x['call_id'] for x in responses},'settled response missing'
    initial=read(folder/'initial-payload.json')
    gates=lines(folder/'gate.jsonl')
    proposal_gates=[g for g in gates if g.get('op')=='propose']
    control_gates=[g for g in gates if g.get('op')=='control']
    evaluation=report.get('evaluation',{})
    # A successful RPC acknowledgement is distinct from a proposal allowed flag.
    allowed=[g for g in proposal_gates if g.get('ok') and (g.get('result') or {}).get('allowed') is True]
    rejected=[g for g in proposal_gates if not g.get('ok') or (g.get('result') or {}).get('allowed') is not True]
    if evaluation.get('production_gate_passed') is True:assert len(allowed)>0
    aggregates={'prompt_tokens':sum(x['prompt_tokens'] for x in responses),
                'completion_tokens':sum(x['completion_tokens'] for x in responses),
                'reasoning_tokens':sum(x['reasoning_tokens'] for x in responses) if all(x['reasoning_tokens'] is not None for x in responses) else None,
                'non_reasoning_tokens_derived':sum(x['non_reasoning_tokens_derived'] for x in responses) if all(x['non_reasoning_tokens_derived'] is not None for x in responses) else None,
                'cached_prompt_tokens':sum(x['cached_prompt_tokens'] for x in responses),
                'transport_elapsed_seconds':sum(x['transport_elapsed_seconds'] for x in responses),
                'ledger_cost_cny':cost,'physical_requests':len(settled_ids),
                'metered_requests':len(final),'initial_request_text_unicode_codepoints':text_chars(initial)}
    return {'case':report['case'],'arm':report['arm'],'mode':report['mode'],
            'split':report.get('split'),'kind':report.get('kind'),'status':report['status'],
            'settings':report['settings'],'input_verified':report.get('input_verified'),
            'initial_payload_file_sha256':sha(folder/'initial-payload.json'),
            'initial_request_image_count':len(image_urls(initial)),
            'initial_request_image_sha256':[hashlib.sha256(x.encode()).hexdigest() for x in image_urls(initial)],
            'aggregates':aggregates,'responses':responses,
            'first_response_complete':responses[0]['complete'] if responses else None,
            'final_response_complete':responses[-1]['complete'] if responses else None,
            'additional_physical_requests':max(0,len(settled_ids)-1),
            'final_per_id_ledger':[final[k] for k in sorted(final)],
            'all_ledgers_closed':True,
            'gate_summary':{'rpc_attempts':len(gates),'proposal_attempts':len(proposal_gates),
                            'proposal_allowed':len(allowed),'proposal_rejected':len(rejected),
                            'control_attempts':len(control_gates),
                            'native_parser_passed':evaluation.get('native_parser_passed'),
                            'production_proposal_gate_passed':evaluation.get('production_gate_passed')},
            'evaluation':evaluation,'actions':evaluation.get('actions'),
            'control_request':report.get('control_request'),'control_gate':report.get('control_gate'),
            'control_reason':report.get('control_reason'),'error':report.get('error'),
            'terminal_boundary':report['status'] if report['status'] in ('needs_critic_completion_chain','needs_failure_review','needs_control_continuation') else None,
            'needs_new_interaction':report['status']=='proposal_allowed_needs_interaction',
            'task_success_established':False,'semantic_quality_scored':False,
            'elapsed_definition':'Sum of request_settled.detail.elapsed_seconds; no setup/reconstruction. Includes network/provider waiting and generation.',
            'source_files':{str(p.relative_to(D)):sha(p) for p in folder.iterdir() if p.is_file()}}

def compare_context(case):
    p=D/'preflight'/case
    a=read(p/'A-context.json');b=read(p/'B-context.json');meta=read(p/'result.json')
    assert a['system']==b['system'] and a['images']==b['images']
    pa=a['payload'];pb=b['payload'];memory=records_diff(pa.get('memory',[]),pb.get('memory',[]))
    assert memory['whole_record_multisets_equal'],'memory content changed'
    fields={}
    for name in ['facts','unresolved_issues','incomplete_plans','analysis_and_conclusions']:
        xs=pa.get('structured_context',{}).get(name,[]);ys=pb.get('structured_context',{}).get(name,[])
        if xs!=ys:fields[name]=records_diff(xs,ys)
    for id in pa.get('evidence',{}).keys()&pb.get('evidence',{}).keys():assert pa['evidence'][id]==pb['evidence'][id]
    return {'preflight':meta,'changed_payload_paths':sorted(paths_changed(pa,pb)),
            'memory':memory,'memory_order_A':[m['id'] for m in pa.get('memory',[])],
            'memory_order_B':[m['id'] for m in pb.get('memory',[])],
            'structured_changes':fields,'evidence_ids_A':list(pa.get('evidence',{})),
            'evidence_ids_B':list(pb.get('evidence',{})),
            'evidence_added':sorted(pb.get('evidence',{}).keys()-pa.get('evidence',{}).keys()),
            'evidence_removed':sorted(pa.get('evidence',{}).keys()-pb.get('evidence',{}).keys()),
            'raw_images_equal':True,'system_equal':True,
            'context_management_A':pa.get('context_management'),'context_management_B':pb.get('context_management')}

def main():
    verification=verify_inputs()
    summary=read(D/'live-summary.json')
    pairs=[];all_arms=[]
    # Include every recorded live case; no selecting by favourable output.
    for case in sorted({x['case'] for x in summary['records']}):
        arms={arm:measure_arm(D/'live'/case/arm) for arm in ['A','B'] if (D/'live'/case/arm/'result.json').exists()}
        all_arms.extend(arms.values())
        context=compare_context(case)
        pair={'case':case,'context':context,'arms':arms,'paired':len(arms)==2}
        if len(arms)==2:
            a,b=arms['A'],arms['B']
            assert a['settings']==b['settings'],'model settings diverged'
            assert a['initial_request_image_sha256']==b['initial_request_image_sha256'],'images diverged'
            deltas={k:{'A':v,'B':b['aggregates'][k],
                       'B_minus_A':None if v is None or b['aggregates'][k] is None else b['aggregates'][k]-v,
                       'percent_change_vs_A':None if v is None or b['aggregates'][k] is None else pct(v,b['aggregates'][k])}
                    for k,v in a['aggregates'].items()}
            pair.update(deltas=deltas,actions_equal=a['actions']==b['actions'],
                        actions_A=a['actions'],actions_B=b['actions'],
                        complete_output_pair=a['final_response_complete'] is True and b['final_response_complete'] is True,
                        local_proposal_comparison={'A':a['gate_summary']['production_proposal_gate_passed'],
                                                   'B':b['gate_summary']['production_proposal_gate_passed']},
                        gate_regression=a['gate_summary']['production_proposal_gate_passed'] is True and b['gate_summary']['production_proposal_gate_passed'] is False,
                        semantic_quality_assessment='requires independent screenshot/task-evidence rubric; proposal allowance alone does not establish correctness',
                        task_success_inferred=False)
        pairs.append(pair)
    cost=sum(a['aggregates']['ledger_cost_cny'] for a in all_arms)
    calls=sum(a['aggregates']['metered_requests'] for a in all_arms)
    assert math.isclose(cost,summary['cost_cny'],abs_tol=1e-9) and calls==summary['calls']
    aggregate_by_arm={}
    for arm in ['A','B']:
        rows=[p['arms'][arm] for p in pairs if p['paired']]
        aggregate_by_arm[arm]={k:sum(a['aggregates'][k] for a in rows) for k in
            ['prompt_tokens','completion_tokens','cached_prompt_tokens','ledger_cost_cny','transport_elapsed_seconds','physical_requests']}
    pooled_deltas={k:{'A':v,'B':aggregate_by_arm['B'][k],
                       'B_minus_A':aggregate_by_arm['B'][k]-v,
                       'percent_change_vs_A':pct(v,aggregate_by_arm['B'][k])}
                   for k,v in aggregate_by_arm['A'].items()}
    result={'date':'2026-11-03','scope':'Frozen local Solver proposal pairs; no executed GUI results',
            'verification':verification,'new_model_calls_by_this_script':0,'new_gui_actions_by_this_script':0,
            'pairs':pairs,'pooled_descriptive_deltas':pooled_deltas,
            'total_settled_cost_cny':round(cost,7),'total_metered_requests':calls,
            'all_accounting_closed':True,'complete_pair_count':sum(p.get('complete_output_pair',False) for p in pairs),
            'gate_regression_count':sum(p.get('gate_regression',False) for p in pairs),
            'cost_saving_definition':'Negative ledger_cost_cny percent_change_vs_A. Descriptive paired sums, not causal population estimate.',
            'latency_cautions':['Transport durations include provider waiting; cache states may differ.',
                               'One observation per arm per task; reversed arm order across tasks reduces but does not eliminate order confounding.',
                               'No confidence interval or population success-rate claim is warranted.'],
            'quality_cautions':['Complete output, parsing, proposal allowance, semantic local decision quality and task success are separate outcomes.',
                               'DONE/FAIL/control continuation boundaries are not counted as allowed GUI proposals or task completion.',
                               'No later historical screenshot is evidence of a proposed new action result.']}
    output=R/'metrics-new.json'
    if output.exists():raise FileExistsError('retain prior analysis: '+str(output))
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'pairs':len(pairs),'complete_pairs':result['complete_pair_count'],
                      'gate_regressions':result['gate_regression_count'],'total_cost_cny':round(cost,7),
                      'paired_descriptive_deltas':pooled_deltas},ensure_ascii=False,indent=2))

if __name__=='__main__':main()
