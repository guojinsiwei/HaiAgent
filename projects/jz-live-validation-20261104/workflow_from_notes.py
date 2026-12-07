"""One bounded workflow proposal from real source-bound collaboration notes."""
from pathlib import Path
import json,sys,subprocess,traceback
R=Path(__file__).resolve().parent;RT=R/'runtime-r4'
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz');NODE=str(B/'.venv/bin/node')
sys.path.insert(0,str(RT/'yz_source'))
from python.runtime import MeteredClient
from python.collaboration_learning import build_learning_input,_bytes,_hash,_system,_write,_submit_output,validate_learning_config
out=R/'workflow-from-notes-r4';out.mkdir()
source=R/'task-1/collaboration-learning'
raw=(source/'source.json').read_bytes();snapshot=json.loads(raw)
audit=(source/'agent-source.jsonl').read_bytes();(out/'agent-source.jsonl').write_bytes(audit);(out/'source.json').write_bytes(raw)
context=json.loads(subprocess.check_output([NODE,str(RT/'cli.mjs'),'learning-context','--registry',str(R/'registry-r4')],text=True))
cfg=json.loads((R/'learning-recovery-r4/run-config.json').read_bytes());cfg.update(max_requests=1,max_seconds=900,role_reasoning_effort='low')
cfg['collaboration_learning']['max_output_tokens']=32768
data=build_learning_input(snapshot,_hash(raw),[json.loads(l) for l in audit.splitlines() if l.strip()],79800,context)
data['agent_log_sha256']=_hash(audit)
prior=json.loads((R/'learning-recovery-r4/collaboration-learning/proposal.json').read_bytes())
focus='''This is the workflow-proposal stage after source-bound task/collaboration notes were recorded.
Analyze the supplied current graph together with the prior UNEVALUATED lessons below.
Propose a concrete executable workflow change when supported by the cited coordination evidence.
In particular assess the observed pending-transition-before-monitor sequencing hypothesis; the graph
already permits raw-frame monitoring, so an extra conversion is a testable hypothesis, not a guaranteed fix.
Retain native acceptance, billing and real observation boundaries. Emit the full graph and workflow_sources
for a graph proposal, with at most three supported task/collaboration experiences when appropriate.
An experience-only duplicate is not a graph proposal. If no useful graph change is supported, return
empty experiences/retire_ids and explain no_candidate. Do not invent evidence or task success.
Unvalidated prior lessons (their historical IDs belong only in source citations):
'''+json.dumps(prior['experiences'],ensure_ascii=False)
payload={'model':cfg['role_model'],'temperature':0,'max_tokens':32768,'reasoning_effort':'low',
         'messages':[{'role':'system','content':_system(data,snapshot)+'\n'+focus},{'role':'user','content':_bytes(data).decode()}]}
_write(out/'input.json',data);_write(out/'request.json',payload);_write(out/'run-config.json',cfg)
client=MeteredClient(cfg,out)
try:
    output=client.complete('collaboration_learning_workflow',payload);(out/'response.txt').write_text(output)
    result=_submit_output(output,data,snapshot,validate_learning_config(cfg),out,out/'request.json',out/'response.txt',False,NODE,None)
except BaseException as error:
    traceback.print_exc();result={'status':'failed','error_type':type(error).__name__,'error':str(error)}
_write(out/'result.json',result);print(json.dumps(result))
