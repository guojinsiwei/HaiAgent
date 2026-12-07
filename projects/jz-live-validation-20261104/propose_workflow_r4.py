"""New bounded reflection on unchanged native source; never retry unknown GUI call."""
from pathlib import Path
import json,subprocess,sys,shutil,sqlite3,traceback
R=Path(__file__).resolve().parent
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
NODE=str(B/'.venv/bin/node');RT=R/'runtime-r4'
sys.path.insert(0,str(RT/'yz_source'))
from python.runtime import MeteredClient
from python.collaboration_learning import learn_from_task
def cli(*args):return json.loads(subprocess.check_output([NODE,str(RT/'cli.mjs'),*args],text=True))
source=R/'task-1/collaboration-learning';old=json.loads((source/'ledger.json').read_bytes())
assert old['calls']==[], 'never repeat an analysis request whose outcome is uncertain'
assert not (source/'response.txt').exists()
assert json.loads((source/'status.json').read_bytes())['message']=='wall-time limit reached'
assert cli('lock')['sha256']==json.loads((R/'source-lock-r4.json').read_bytes())['sha256']
cli('init','--registry',str(R/'registry-r4'),'--main-workflow','yes')
out=R/'workflow-proposal-r4';out.mkdir()
shutil.copyfile(source/'agent-source.jsonl',out/'agent.jsonl')
snapshot=json.loads((source/'source.json').read_bytes())
cfg=json.loads((R/'task-1/config.json').read_bytes())
cfg.update(max_seconds=900,budget_cny=2,max_requests=2,role_reasoning_effort='low',
    shared_budget={'path':str(R/'budget.sqlite'),'bucket':'learning_recovery','total_limit_cny':10,'bucket_limit_cny':2},
    collaboration_learning={'enabled':True,'registry_dir':str(R/'registry-r4'),'max_input_chars':80000,'max_output_tokens':32768})
(out/'run-config.json').write_text(json.dumps(cfg,indent=2))
(out/'recovery-provenance.json').write_text(json.dumps({'original_source':str(source),'original_reflection_sent':False,'original_unknown_monitor_reservation_retained':True,'new_runtime':str(RT)},indent=2))
class Recorded(MeteredClient):
    def complete(self,role,payload):
        with (out/'requests.jsonl').open('a') as f:f.write(json.dumps({'role':role,'payload':payload})+'\n')
        return super().complete(role,payload)
client=Recorded(cfg,out)
try:result=learn_from_task(cfg,out,client,snapshot,NODE)
except BaseException as error:
    traceback.print_exc();result={'status':'failed','error_type':type(error).__name__,'error':str(error)}
finally:
    with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as db:
        accounting=[{'status':s,'calls':n,'cny':c} for s,n,c in db.execute('select status,count(*),sum(charge) from calls group by status')]
    (out/'result.json').write_text(json.dumps({'learning':result,'accounting':accounting},indent=2))
print(json.dumps(result))
