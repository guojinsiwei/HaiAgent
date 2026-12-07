"""Read-only measurement of the completed v0.3 experiment; no model calls."""
import json,pathlib,hashlib,math,collections
R=pathlib.Path(__file__).resolve().parent
PROJECT=R.parent
D=PROJECT/'validation-20261103/results-evidence'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def lines(p):return [json.loads(x) for x in p.read_text(encoding='utf-8').splitlines()] if p.exists() else []
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def canonical(v):return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'))
lock=read(PROJECT/'artifacts/release-lock.json')
for x in lock['files']:assert digest(PROJECT/'yz_source'/x['path'])==x['sha256'],x['path']
manifest=read(D/'archive-manifest.json')
for x in manifest:assert digest(D/x['path'])==x['sha256'],x['path']
reddit='visualwebarena-reddit-132-14703c-52'
normal='webarena_verified-668-03e75c-70'
def text_chars(payload):
 n=0
 for m in payload['messages']:
  value=m.get('content')
  if isinstance(value,str):n+=len(value)
  elif isinstance(value,list):n+=sum(len(x.get('text','')) for x in value if x.get('type')=='text')
 return n
def measure(case,arm,mode='live'):
 p=D/mode/case/arm
 result=read(p/'result.json');events=lines(p/'transport-events.jsonl')
 response_rows=lines(p/'model-responses.jsonl')
 ledger={}
 for x in lines(p/'cost-ledger.jsonl'):ledger[x['id']]=x
 assert all(x['status']=='settled' for x in ledger.values())
 gates=lines(p/'gate.jsonl')
 output={'case':case,'arm':arm,'mode':mode,'status':result['status'],
  'physical_requests':len(ledger),'settled_ledger_cost_cny':sum(x['charge_cny'] for x in ledger.values()),
  'all_ledger_rows_settled':True,'gate_attempts':len(gates),'gate_passes':sum(x['ok'] for x in gates),
  'gate_errors':[x.get('error') for x in gates if not x['ok']],
  'request_text_unicode_codepoints':text_chars(read(p/'initial-payload.json')),
  'initial_payload_sha256':digest(p/'initial-payload.json'),'responses':[]}
 for response in response_rows:
  choice=response['choices'][0];msg=choice['message'];u=response['usage']
  settled=next(e for e in events if e['phase']=='request_settled' and e['call_id']==response['id'])
  output['responses'].append({'finish_reason':choice['finish_reason'],
    'prompt_tokens':u['prompt_tokens'],'completion_tokens':u['completion_tokens'],
    'reasoning_tokens':u.get('completion_tokens_details',{}).get('reasoning_tokens'),
    'non_reasoning_tokens_derived':u['completion_tokens']-u.get('completion_tokens_details',{}).get('reasoning_tokens',0),
    'cached_prompt_tokens':u.get('prompt_tokens_details',{}).get('cached_tokens',0),
    'visible_content_unicode_codepoints':len(msg.get('content') or ''),
    'transport_elapsed_seconds':settled['detail']['elapsed_seconds'],
    'elapsed_definition':'request_settled.detail.elapsed_seconds; excludes test setup; includes transport/provider generation',
    'complete':choice['finish_reason']=='stop'})
 output['source_files']={str(x.relative_to(D)):digest(x) for x in p.iterdir() if x.is_file() and x.name in ['result.json','gate.jsonl','transport-events.jsonl','model-responses.jsonl','initial-payload.json','cost-ledger.jsonl']}
 return output
a=measure(reddit,'A');b=measure(reddit,'B');na=measure(normal,'A');nb=measure(normal,'B','shared')
pa=read(D/'preflight'/reddit/'A-context.json')['payload'];pb=read(D/'preflight'/reddit/'B-context.json')['payload']
changed=[]
for key in pa:
 if pa[key]==pb[key]:continue
 assert key=='structured_context'
 for field in pa[key]:
  if pa[key][field]==pb[key][field]:continue
  xs=pa[key][field];ys=pb[key][field]
  assert collections.Counter(canonical(x) for x in xs)==collections.Counter(canonical(x) for x in ys)
  changed.append({'path':key+'.'+field,'record_count':len(xs),
    'permutation_B_from_A_zero_based':[next(i for i,x in enumerate(xs) if x==y) for y in ys],
    'moved_positions':[i for i,(x,y) in enumerate(zip(xs,ys)) if x!=y],
    'original_record_keys':[x.get('text','').split(']')[0]+']' for x in xs],
    'candidate_record_keys':[x.get('text','').split(']')[0]+']' for x in ys],
    'whole_records_equal':True})
assert pa['memory']==pb['memory']
ra=a['responses'][0];rb=b['responses'][0]
deltas={k:rb[k]-ra[k] for k in ['prompt_tokens','completion_tokens','reasoning_tokens','non_reasoning_tokens_derived','cached_prompt_tokens','transport_elapsed_seconds']}
deltas.update({'ledger_cost_cny':b['settled_ledger_cost_cny']-a['settled_ledger_cost_cny'],
 'request_text_unicode_codepoints':b['request_text_unicode_codepoints']-a['request_text_unicode_codepoints'],
 'transport_elapsed_percent':100*(rb['transport_elapsed_seconds']/ra['transport_elapsed_seconds']-1)})
result={'date':'2026-11-03','runtime_sha256':lock['sha256'],'runtime_file_hashes_verified':True,
 'source_archive_file_count':len(manifest),'source_archive_hashes_verified':True,
 'new_model_calls':0,'new_gui_actions':0,
 'pair':{'case':reddit,'A':a,'B':b,'B_minus_A':deltas,
   'memory_order_changed':False,'memory_content_changed':False,
   'structured_changes':changed,'input_reduction_observed':False,
   'quality_assessment':'Both outputs truncated before production apply. No completed gate evaluation and no usable complete Planner answer. Relative quality cannot be established.',
   'benefit_assessment':'Measured input-token saving and ledger-cost saving are both zero. B single-call transport elapsed is longer, but one sequential pair with unequal cache state cannot identify a causal slowdown.',
   'confounds':['One pair only, deterministic temperature does not ensure identical service behaviour.',
     'A precedes B; B cached 26880 prompt tokens and A cached zero.',
     'Both hit the same output limit; complete decision quality was censored.',
     'Ledger charges use existing runtime accounting; supplier wallet discounts are not independently measured.']},
 'normal_control':{'A':na,'B_shared':nb,'independent_generations':1,
   'same_request_sha256_in_results':read(D/'live'/normal/'A/result.json')['initial_payload_sha256']==read(D/'shared'/normal/'B/result.json')['initial_payload_sha256'],
   'same_final_gate_value':lines(D/'live'/normal/'A/gate.jsonl')[-1]['value']==lines(D/'shared'/normal/'B/gate.jsonl')[-1]['value'],
   'interpretation':'One new complete response passes two independent production apply paths. This is local protocol/control compatibility, not two model samples or proof of task correctness.'},
 'coverage':{'frozen_cases':4,'changed_cases':1,'effective_memory_order_pairs':0,'effective_solver_pairs':0,'complete_changed_pairs':0},
 'overall':{'benefit_proven':False,'quality_gain_proven':False,'cost_saving_percent_on_changed_pair':0.0,
   'existing_total_physical_requests':a['physical_requests']+b['physical_requests']+na['physical_requests'],
   'existing_total_settled_ledger_cost_cny':round(sum(x['settled_ledger_cost_cny'] for x in [a,b,na]),7)}}
(R/'metrics-existing.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'pair_delta':deltas,'structured_changes':changed,'normal_gate_passes':[na['gate_passes'],nb['gate_passes']],'total':result['overall']},ensure_ascii=False,indent=2))
