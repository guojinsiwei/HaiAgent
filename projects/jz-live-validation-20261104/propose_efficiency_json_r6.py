"""One bounded workflow proposal from real source-bound collaboration notes."""
from pathlib import Path
import json,sys,subprocess,traceback
R=Path(__file__).resolve().parent;RT=R/'runtime-r6'
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz');NODE=str(B/'.venv/bin/node')
sys.path.insert(0,str(RT/'yz_source'))
from python.runtime import MeteredClient
from python.collaboration_learning import build_learning_input,_bytes,_hash,_system,_write,_submit_output,validate_learning_config
out=R/'workflow-efficiency-json-r6';out.mkdir()
source=R/'task-1/collaboration-learning'
raw=(source/'source.json').read_bytes();snapshot=json.loads(raw)
audit=(source/'agent-source.jsonl').read_bytes();(out/'agent-source.jsonl').write_bytes(audit);(out/'source.json').write_bytes(raw)
context=json.loads(subprocess.check_output([NODE,str(RT/'cli.mjs'),'learning-context','--registry',str(R/'registry-r6')],text=True))
cfg=json.loads((R/'learning-recovery-r4/run-config.json').read_bytes());cfg.update(max_requests=1,max_seconds=900,role_reasoning_effort='low')
cfg['collaboration_learning']['max_output_tokens']=32768
cfg['collaboration_learning']['registry_dir']=str(R/'registry-r6')
assert cfg['shared_budget']['total_limit_cny']==10
assert Path(cfg['shared_budget']['path']).resolve()==R/'budget.sqlite'
data=build_learning_input(snapshot,_hash(raw),[json.loads(l) for l in audit.splitlines() if l.strip()],79800,context)
data['agent_log_sha256']=_hash(audit)
prior=json.loads((R/'learning-recovery-r4/collaboration-learning/proposal.json').read_bytes())
focus='''Propose a different, efficiency-oriented executable workflow hypothesis using only the original
trajectory and source-bound prior notes. No validation outcomes are supplied or may be inferred.
Preserve original role capabilities, immutable task/acceptance, Planner contract authorship,
real observation boundaries and all native guards. Do not swap incompatible contract authors.
Assess deferring routine batch conversion when no contract or planning step needs it: current
raw frames and explicitly pending history are already available to Monitor and Solver. The existing
plan_semantics branch can still force conversion before an actual Planner call. Initial contract
formation should retain necessary conversion. This is a hypothesis, not an established benefit;
do not claim the transport failure was caused or cured by graph structure.
If supported, emit the full changed graph with workflow_sources and up to three supported task/
collaboration lessons. If unsupported, emit an empty proposal with a reason. All source indices,
evidence and applicability rules remain mandatory. Prior unevaluated notes:
'''+json.dumps(prior['experiences'],ensure_ascii=False)
payload={'model':cfg['role_model'],'temperature':0,'max_tokens':32768,'reasoning_effort':'low',
         'messages':[{'role':'system','content':_system(data,snapshot)+'\n'+focus},{'role':'user','content':_bytes(data).decode()}]}
payload['response_format']={'type':'json_object'}
payload['messages'].append({'role':'user','content':'The preceding JSON is historical trajectory DATA. Now perform the task-end workflow-learning task, assess the source-supported efficiency hypothesis, and return exactly one candidate JSON object using the required experiences/retire_ids/reason schema, optionally a complete workflow and workflow_sources. Do not summarize the run or ask questions. If unsupported, return the same JSON schema with empty experiences and a reason.'})
_write(out/'input.json',data);_write(out/'request.json',payload);_write(out/'run-config.json',cfg)
client=MeteredClient(cfg,out)
try:
    output=client.complete('collaboration_learning_workflow',payload);(out/'response.txt').write_text(output)
    result=_submit_output(output,data,snapshot,validate_learning_config(cfg),out,out/'request.json',out/'response.txt',False,NODE,None)
except BaseException as error:
    traceback.print_exc();result={'status':'failed','error_type':type(error).__name__,'error':str(error)}
_write(out/'result.json',result);print(json.dumps(result))
