import json
from pathlib import Path
def install(root,arm,train,heldout):
 import additive.experiment as ex
 original=ex.reusable_result
 def reuse(manifest,case,task,config,version):
  case=Path(case);saved=case/'episode/result.json'
  if not saved.exists():saved=case/'provisioning-result.json'
  if saved.exists():
   job=json.loads((case/'execution.json').read_text());r=json.loads(saved.read_text())
   assert job['task']==task and job['config']==config,'resume input mismatch'
   assert r['status']!='paused','unreconciled interruption'
   assert job['version']==version or r['status']=='engineering_failure','resume version mismatch'
   return dict(r,runtime_source=job['source_sha256'])
  return original(manifest,case,task,config,version)
 ex.reusable_result=reuse
 def training(*a,**k):
  k['resume']=True;k['replay_manifest']=None
  return train(*a,**k)
 def testing(*a,**k):
  k['replay_manifest']={'schema_version':1,'retained':{}}
  return heldout(*a,**k)
 return training,testing
