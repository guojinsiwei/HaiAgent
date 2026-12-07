"""Frozen five-role SUZ source and independent OSWorld accounting."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
CAMPAIGN=ROOT.parent.parent
SOURCE=CAMPAIGN/'SUZ'

def source_hash():
    h=hashlib.sha256()
    lock=json.loads((CAMPAIGN/'source-lock.json').read_text())['files']
    for name,expected in sorted(lock.items()):
        relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts:raise ValueError('Invalid source-lock path')
        data=(SOURCE/relative).read_bytes()
        if hashlib.sha256(data).hexdigest()!=expected:raise RuntimeError('Frozen SUZ source changed: '+name)
        h.update(name.encode());h.update(data)
    return h.hexdigest()

def deployment_hash():
    h=hashlib.sha256(source_hash().encode())
    for name in ['common.py','model-config.json','environment.py','worker.py','task-manifest.json',
                 'grading_cache.py','cache_assets.py','desktop_ready.py','network_gate.py','runtime_guard.py','preflight_os.py']:
        h.update(name.encode());h.update((ROOT/name).read_bytes())
    for name in ['runtime_preflight.py','source-lock.json']:
        h.update(('campaign/'+name).encode());h.update((CAMPAIGN/name).read_bytes())
    return h.hexdigest()

def verify_ready():
    gate=json.loads((ROOT/'runtime-ready.json').read_text())
    if not (gate['passed'] and gate['model_calls']==0 and gate['deployment_sha256']==deployment_hash()):
        raise RuntimeError('Current OSWorld deployment has no matching zero-inference readiness receipt')
    if not json.loads((CAMPAIGN/'experiment.json').read_text())['authorized']:
        raise RuntimeError('Campaign authorization missing')
    return gate

def config(task,mode,bucket=None):
    if mode!='suz':raise ValueError('This campaign runs only the five-role SUZ arm')
    base=json.loads((ROOT/'model-config.json').read_text())
    return {**base,'task_id':task,'mode':'suz','budget_cny':8,'source_sha256':source_hash(),
      'deployment_sha256':deployment_hash(),'shared_budget':{'path':str(CAMPAIGN/'accounting/budget.sqlite'),
      'bucket':'osworld/suz/'+task,'total_limit_cny':800,'bucket_limit_cny':8}}
