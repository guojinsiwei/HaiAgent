"""Validate all reused production inputs without model calls or GUI actions."""
from pathlib import Path
import hashlib,json,subprocess,sys
from batch_recovery import validate_resume_source,review_closed_reservations
R=Path(__file__).resolve().parent
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
assert str(R)=='/data/share/lizh639/jz-live-validation-20261104/fast-batch-20261105'
sys.path.insert(0,str(R/'runtime-r2/yz_source'))
from python.batch_learning import build_batch_input
from python.collaboration_learning import _hash,_bytes
manifest=json.loads((R/'manifest.json').read_bytes());old_lock=json.loads((R/'source-lock.json').read_bytes())['sha256']
old=json.loads((R/'registry/experience-store.json').read_bytes())
config=json.loads((R/'train-1/config.json').read_bytes())['collaboration_evolution']
training=sorted((r for r in manifest['tasks'] if r['split']=='train'),key=lambda r:({'os':0,'chrome':1,'vlc':2}[r['domain']],r['id']))
sources=[];proofs={}
for i,row in enumerate(training,1):
    task=json.loads((B/'OSWorld/evaluation_examples/examples'/row['domain']/(row['id']+'.json')).read_bytes())
    file,proof=validate_resume_source(R,'train-'+str(i),task,old_lock,config)
    raw=file.read_bytes();snapshot=json.loads(raw);assert raw==_bytes(snapshot)
    sources.append({'task_id':row['id'],'snapshot':snapshot,'snapshot_sha256':_hash(raw)});proofs['train-'+str(i)]=proof
data=build_batch_input(manifest,sources);rows=[data,*data['batch_trajectories']]
retained=review_closed_reservations(R)
report={'source_hashes':[s['snapshot_sha256'] for s in sources],
    'training_proofs':proofs,'total_input_chars':len(_bytes(data).decode('utf-8')),
    'feedback_counts':[len(row['feedback']) for row in rows],
    'retained_unknown_cny':sum(row['retained_cny'] for row in retained),
    'api_calls':0,'gui_actions':0,'training_reused':len(sources),'shared_budget':str(R/'budget.sqlite')}
(R/'preflight-r2.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='training_proofs'}))
