"""Real learner, hand-authored synthetic evidence, no prescribed graph or GUI."""
from pathlib import Path
import argparse,copy,json,subprocess,sys,hashlib
R=Path(__file__).resolve().parent
BASE=R.parent/'fast-batch-20261105'
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
NODE=str(B/'.venv/bin/node')
sys.path.insert(0,str(BASE/'runtime-r2/yz_source'))
from python.batch_learning import build_batch_input,learn_batch
from python.collaboration_learning import _bytes,_hash
from python.runtime import MeteredClient

def save(path,value):path.write_bytes(_bytes(value))
def cli(*args):return json.loads(subprocess.check_output([NODE,str(BASE/'runtime-r2/cli.mjs'),*args],text=True))

def main(live=False):
    assert str(R)=='/data/share/lizh639/jz-live-validation-20261104/injection-model-probe-20261105'
    assert not (BASE/'USER-STOP.json').exists()
    out=R/'prepared';registry=out/'registry'
    if not out.exists():
        out.mkdir();cli('init','--registry',str(registry),'--main-workflow','yes')
        parent=cli('runtime-config','--registry',str(registry),'--mode','enforce')['config']
        manifest={'tasks':[],'evolution_plan':{'min_distinct_training_tasks':8,'min_domains':3}}
        for i in range(8):
            task='synthetic-coordination-'+str(i)
            manifest['tasks'].append({'id':task,'split':'train','domain':['editor','browser','settings'][i%3]})
            observation=('Converter provided a complete, current semantic observation. Periodic Monitor repeated that observation without identifying new discrepancies. Final Critic independently rejected unsupported completion claims. The extra periodic check consumed a model call.' if i<6 else
                'Converter could not produce a reliable current summary. Monitor compared the available observations, identified missing prerequisites, and helped Solver avoid repeating an ineffective action. Final Critic remained necessary.')
            snap={'taskId':task,'instruction':'Synthetic coordination evidence; not a real benchmark task.',
                'step':1,'halted':'synthetic_completed','collaborationEvolution':parent,'evidence':{},
                'events':[{'type':'role_applied','role':'planner','step':0},
                    {'type':'main_workflow_step','step':0,'synthetic':True,'hand_authored_experience':observation},
                    {'type':'halt','reason':'synthetic_completed','step':1}]}
            save(out/(task+'.json'),snap)
        save(out/'manifest.json',manifest)
    manifest=json.loads((out/'manifest.json').read_bytes());files=[out/(r['id']+'.json') for r in manifest['tasks']]
    sources=[{'task_id':json.loads(p.read_bytes())['taskId'],'snapshot':json.loads(p.read_bytes()),'snapshot_sha256':_hash(p.read_bytes())} for p in files]
    data=build_batch_input(manifest,sources);save(out/'reviewable-input.json',data)
    cfg=json.loads((BASE/'model-config-r2.json').read_bytes())
    cfg.update(batch_registry=str(registry),task_id='synthetic-real-learner-probe',budget_cny=2,
        max_requests=2,max_seconds=300,transport_recoveries=0,initial_output_tokens=32768,max_output_tokens=32768)
    assert cfg['shared_budget']=={'path':str(BASE/'budget.sqlite'),'bucket':'batch','total_limit_cny':10,'bucket_limit_cny':10}
    reserve=(cfg['max_input_tokens']*cfg['input_cny_per_million']+cfg.get('max_billable_output_tokens',32768)*cfg['output_cny_per_million'])/1e6
    if not live:
        print(json.dumps({'prepared':True,'input_sha256':_hash(_bytes(data)),'source_tasks':8,'max_real_calls':2,
            'step_limit_cny':2,'shared_total_limit_cny':10,'reserve_per_call_cny':reserve,'api_calls':0,'gui_actions':0}));return
    auth=json.loads((R/'authorization.json').read_bytes())
    assert auth=={'approved':True,'step_limit_cny':2,'shared_total_limit_cny':10,'source':'synthetic_hand_authored','max_calls':2}
    assert not (R/'learning').exists() and not (R/'meter').exists(),'No duplicate real request'
    meter=MeteredClient(cfg,R/'meter')
    class SyntheticSourceRealModel:
        # Source provenance remains synthetic even though the response is real.
        testing=True
        def complete(self,role,payload):return meter.complete(role,payload)
    before=cli('status','--registry',str(registry))
    status={}
    try:
        learned=learn_batch(cfg,manifest,files,R/'learning',SyntheticSourceRealModel(),NODE)
        candidate=learned.get('candidate')
        parent=before['versions'][before['active']]
        status={'learning_status':learned['status'],'real_model':True,'source_provenance':'synthetic',
            'workflow_changed':bool(candidate and candidate.get('workflow')!=parent.get('workflow')),
            'candidate_id':candidate.get('id') if candidate else None,
            'quarantined':candidate.get('quarantined') if candidate else None,'gui_actions':0}
    except BaseException as error:
        status={'status':'failed','error':str(error),'gui_actions':0};raise
    finally:
        status['active_unchanged']=cli('status','--registry',str(registry))['active']==before['active']
        save(R/'result.json',status)
    print(json.dumps(status))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--live',action='store_true');args=parser.parse_args();main(args.live)
