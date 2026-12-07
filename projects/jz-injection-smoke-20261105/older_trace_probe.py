"""One additional authorized reflection, original older native trajectory."""
from pathlib import Path
import json,sys,subprocess
R=Path(__file__).resolve().parent;BASE=R.parent/'fast-batch-20261105'
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz');NODE=str(B/'.venv/bin/node')
sys.path.insert(0,str(BASE/'runtime-r2/yz_source'))
from python.runtime import MeteredClient
from python.batch_learning import build_evidence_input
from python.collaboration_learning import build_learning_input,_bytes,_hash,_system,_submit_output,validate_learning_config
def save(path,value):path.write_bytes(_bytes(value))
def cli(*args):return json.loads(subprocess.check_output([NODE,str(BASE/'runtime-r2/cli.mjs'),*args],text=True))
def main():
    assert str(R)=='/data/share/lizh639/jz-live-validation-20261104/injection-model-probe-20261105'
    assert not (BASE/'USER-STOP.json').exists()
    out=R/'older-real-trace';out.mkdir(exist_ok=False);registry=out/'registry'
    cli('init','--registry',str(registry),'--main-workflow','yes')
    initial=cli('runtime-config','--registry',str(registry),'--mode','enforce')
    origin=R.parent/'task-1/collaboration-learning'
    raw=(origin/'source.json').read_bytes();snapshot=json.loads(raw)
    assert snapshot['collaborationEvolution']['version_id']==initial['config']['version_id'],'Different source graph'
    log=(origin/'agent-source.jsonl').read_bytes();rows=[json.loads(l) for l in log.splitlines() if l.strip()]
    (out/'source.json').write_bytes(raw);(out/'agent-source.jsonl').write_bytes(log)
    cli('ingest','--registry',str(registry),'--snapshot',str(out/'source.json'),'--provenance','production_snapshot')
    data=build_evidence_input(snapshot,_hash(raw),160000)
    native=build_learning_input(snapshot,_hash(raw),rows,64000)
    data['role_io']=native['role_io'];data['agent_log_sha256']=_hash(log)
    data['coverage'].update({k:v for k,v in native['coverage'].items() if k.startswith('role_io')});data['coverage']['complete']=False
    assert len(_bytes(data).decode('utf-8'))<=240000
    save(out/'input.json',data)
    cfg=json.loads((BASE/'model-config-r2.json').read_bytes())
    cfg.update(task_id='older-real-trace-probe',budget_cny=2,max_requests=3,max_seconds=300,transport_recoveries=0,
        collaboration_learning={'enabled':True,'registry_dir':str(registry),'max_input_chars':240000,'max_output_tokens':32768})
    assert cfg['shared_budget']=={'path':str(BASE/'budget.sqlite'),'bucket':'batch','total_limit_cny':10,'bucket_limit_cny':10}
    client=MeteredClient(cfg,R/'meter');assert len(client.calls)==2 and all(c['status']=='settled' for c in client.calls.values())
    payload={'model':cfg['role_model'],'temperature':0,'max_tokens':32768,'reasoning_effort':'low',
        'messages':[{'role':'system','content':_system(data,snapshot)+'\nFocus on observed role handoffs, redundant calls and protocol recovery sequences. A supported candidate is a hypothesis for later validation, not a proven improvement. Do not attribute transport or execution-budget termination to workflow defects. An unchanged graph is allowed.'},
            {'role':'user','content':_bytes(data).decode('utf-8')}]}
    save(out/'request.json',payload);status={}
    try:
        output=client.complete('collaboration_learning_older_real_trace',payload)
        (out/'response.txt').write_text(output,encoding='utf-8')
        learned=_submit_output(output,data,snapshot,validate_learning_config(cfg),out,out/'request.json',out/'response.txt',False,NODE,None)
        candidate=learned.get('candidate');status={'status':learned['status'],'candidate_id':candidate.get('id') if candidate else None,
            'workflow_changed':bool(candidate and candidate.get('workflow')!=snapshot['collaborationEvolution'].get('workflow')),'real_model':True,
            'source_task_id':snapshot['taskId'],'input_chars':len(_bytes(data).decode('utf-8')),'gui_actions':0}
    except BaseException as error:status={'status':'failed','error':str(error),'gui_actions':0};raise
    finally:
        status.update(probe_total_calls=len(client.calls),probe_total_accounted_cny=sum(c['charge_cny'] for c in client.calls.values()),
            active_unchanged=cli('status','--registry',str(registry))['active']==initial['registry_version_id'])
        save(out/'result.json',status)
    print(json.dumps(status))
if __name__=='__main__':main()
