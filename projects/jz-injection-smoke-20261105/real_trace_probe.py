"""One remaining real call over existing production traces plus native audit."""
from pathlib import Path
import json,sys,subprocess,copy
R=Path(__file__).resolve().parent;BASE=R.parent/'fast-batch-20261105'
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz');NODE=str(B/'.venv/bin/node')
sys.path.insert(0,str(BASE/'runtime-r2/yz_source'))
from python import batch_learning as batch
from python.collaboration_learning import _bytes,_hash,text_only_trace
from python.runtime import MeteredClient,RunStop
def save(path,value):path.write_bytes(_bytes(value))
def cli(*args):return json.loads(subprocess.check_output([NODE,str(BASE/'runtime-r2/cli.mjs'),*args],text=True))
def main():
    assert str(R)=='/data/share/lizh639/jz-live-validation-20261104/injection-model-probe-20261105'
    assert json.loads((R/'authorization.json').read_bytes())['approved'] is True
    assert not (BASE/'USER-STOP.json').exists()
    out=R/'real-traces';out.mkdir(exist_ok=False);registry=out/'registry'
    cli('init','--registry',str(registry),'--main-workflow','yes')
    initial=cli('status','--registry',str(registry));manifest=json.loads((BASE/'manifest.json').read_bytes())
    sources=[];audit={};proof=[]
    for i in range(1,9):
        folder=BASE/('train-'+str(i));raw=(folder/'batch-source.json').read_bytes();snap=json.loads(raw)
        assert raw==_bytes(snap) and snap==json.loads((folder/'controller.json').read_bytes())
        file=out/('source-'+str(i)+'.json');file.write_bytes(raw);sources.append(file)
        log=(folder/'agent.jsonl').read_bytes();(out/('agent-'+str(i)+'.jsonl')).write_bytes(log)
        rows=[json.loads(line) for line in log.splitlines() if line.strip()]
        audit[snap['taskId']]=(rows,_hash(log))
        proof.append({'task_id':snap['taskId'],'snapshot_sha256':_hash(raw),'agent_log_sha256':_hash(log),'source_directory':str(folder)})
    save(out/'source-proof.json',proof)
    original=batch.build_batch_input
    def enriched(*args,**kwargs):
        data=original(*args,**kwargs)
        for item in [data,*data['batch_trajectories']]:
            rows,sha=audit[item['task']['taskId']]
            eligible=[{'index':i,'value':text_only_trace(row)} for i,row in enumerate(rows)
                if row.get('event') in ('role_protocol_rejected','solver_protocol_rejected','main_workflow_host_operation','main_workflow_host_result')]
            errors=[r for r in eligible if 'rejected' in r['value']['event']]
            others=[r for r in eligible if r not in errors]
            chosen=[];used=0
            for row in [*errors,*reversed(others)]:
                size=len(_bytes(row).decode('utf-8'))
                if used+size<=4500:chosen.append(row);used+=size
            chosen.sort(key=lambda r:r['index']);item['role_io']=chosen;item['agent_log_sha256']=sha
            item['coverage'].update(role_io_total=len(eligible),role_io_omitted=len(eligible)-len(chosen),complete=False)
        assert len(_bytes(data).decode('utf-8'))<=240000
        return data
    batch.build_batch_input=enriched
    cfg=json.loads((BASE/'model-config-r2.json').read_bytes())
    cfg.update(batch_registry=str(registry),task_id='real-trace-workflow-probe',budget_cny=2,max_requests=2,
        max_seconds=300,transport_recoveries=0,initial_output_tokens=32768,max_output_tokens=32768)
    assert cfg['shared_budget']=={'path':str(BASE/'budget.sqlite'),'bucket':'batch','total_limit_cny':10,'bucket_limit_cny':10}
    # Reopen the same probe ledger: the first synthetic-input call still counts.
    meter=MeteredClient(cfg,R/'meter');assert len(meter.calls)==1 and all(c['status']=='settled' for c in meter.calls.values())
    status={}
    try:
        learned=batch.learn_batch(cfg,manifest,sources,out/'learning',meter,NODE)
        candidate=learned.get('candidate');parent=initial['versions'][initial['active']]
        status={'status':learned['status'],'source_provenance':'production_snapshot','real_model':True,
            'workflow_changed':bool(candidate and candidate.get('workflow')!=parent.get('workflow')),
            'candidate_id':candidate.get('id') if candidate else None,'gui_actions':0,
            'experience_kinds':[r.get('kind') for r in candidate.get('experiences',[])] if candidate else []}
    except BaseException as error:
        status={'status':'failed','error':str(error),'gui_actions':0};raise
    finally:
        status['active_unchanged']=cli('status','--registry',str(registry))['active']==initial['active']
        status['probe_total_calls']=len(meter.calls);status['probe_total_accounted_cny']=sum(r['charge_cny'] for r in meter.calls.values())
        save(out/'result.json',status)
    print(json.dumps(status))
if __name__=='__main__':main()
