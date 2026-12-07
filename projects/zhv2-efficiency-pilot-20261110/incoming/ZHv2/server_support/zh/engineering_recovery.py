"""Engineering-only retry queue; scored model failures are never retried here."""
from copy import deepcopy
import hashlib
import json
import os
import shutil
from pathlib import Path
import time

class DeferredClient:
    """Start the model request clock after environment provisioning completes."""
    live=True
    def __init__(self,factory,config,directory):
        self.factory=factory;self.client=None;self.model=config['model']
        self.reasoning_effort=config['reasoning_effort'];self.evidence_directory=Path(directory)
    def complete(self,role,messages):
        if self.client is None:self.client=self.factory()
        return self.client.complete(role,messages)
    @property
    def actual_requests(self):return self.client.actual_requests if self.client is not None else 0
    @property
    def cost(self):return self.client.cost if self.client is not None else 0
    def close(self):
        if self.client is not None:self.client.close()

def deferred_entry(source):
    old='    from additive.client import MeteredModelClient\n'
    new=('    from additive.client import MeteredModelClient as _MeteredModelClient\n'
         '    MeteredModelClient=lambda c,t,d: engineering_recovery.DeferredClient(lambda:_MeteredModelClient(c,t,d),c,d)\n')
    if old in source:source=source.replace(old,new)
    old='            from rpc_client import BrokerClient\n'
    new=('            from rpc_client import BrokerClient as _BrokerClient\n'
         '            BrokerClient=lambda b,a,s: engineering_recovery.DeferredClient(lambda:_BrokerClient(b,a,s),cfg,s)\n')
    if old in source:source=source.replace(old,new)
    return source

def read(p):return json.loads(Path(p).read_text())
def write(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    q=p.with_name(p.name+'.tmp');q.write_text(json.dumps(v,indent=2));q.replace(p)

def reusable_result(manifest,case,task,config,version):
    """Preserve genuine scored protocol failures, without best-of-run selection."""
    from additive.replay import reusable_result as original
    item=manifest['retained'].get(task['task_id']) if manifest else None
    if item:
        result=read(Path(case)/item['result_file'])
        if result.get('status')=='model_protocol_failure':
            assert str(Path(case).resolve())==item['case']
            for relative,digest in item['sha256'].items():
                p=(Path(case)/relative).resolve()
                assert p.is_relative_to(Path(case).resolve())
                assert hashlib.sha256(p.read_bytes()).hexdigest()==digest
            execution=read(Path(case)/'execution.json')
            assert execution['task']==task and execution['config']==config
            if execution['version']==version:
                return dict(result,runtime_source=execution['source_sha256'])
            # The ordinary version check archives the incompatible old attempt.
            changed=deepcopy(manifest)
            changed['retained'][task['task_id']]=dict(item)
            # No protocol outcome is accepted under a different graph.
            archive=Path(manifest['archive'])/'changed-inherited-version'/Path(case).name
            archive.parent.mkdir(parents=True,exist_ok=True)
            assert not archive.exists()
            assert archive.resolve().is_relative_to(Path(manifest['root']).resolve())
            Path(case).rename(archive)
            return None
    return original(manifest,case,task,config,version)

def run_owned(raw,config,clients,environments,task,case,purpose,version,stop):
    """Return only a graded outcome, budget skip or explicit stop.

    Each retry is a fresh owned environment and billing scope. No uncertain
    model request or GUI command is resent. After one zero-start retry, park
    engineering failures rather than consuming the next frozen task ID.
    A new, externally verified readiness epoch permits a further attempt.
    """
    case=Path(case);attempts=case/'engineering-attempts';attempts.mkdir(exist_ok=True)
    marker=case/'admission-wait.json';pending=case/'engineering-pending.json'
    epoch_file=case.parents[3]/'engineering-ready.json'
    attempt=0;last_epoch=None;last=None
    while True:
        if stop():
            return dict(last or {},task_id=task['task_id'],arm=config['arm'],split=task['split'],
                        status='paused',official_score=None,version_id=version['version_id'])
        if last is not None:
            error=str(last.get('error','')).lower()
            uncertain=any(token in error for token in ('model','transport','curl','streamprovider','uncertain','incomplete','readtimeout','unixhttpconnectionpool','backend-pending','backend job still pending','timeout','timed out'))  # current OS uncertain-init guard
            automatic_zero_retry=(attempt==1 and not uncertain and last.get('actual_requests')==0 and last.get('actions')==0)
            while not automatic_zero_retry:
                epoch=epoch_file.stat().st_mtime_ns if epoch_file.exists() else None
                if (epoch is not None and epoch!=last_epoch and not uncertain and attempt==1
                        and last.get('actual_requests')==0 and last.get('actions')==0):
                    last_epoch=epoch;break
                write(marker,dict(waiting=True,pid=os.getpid(),reason='engineering repair pending; task ID not consumed',
                                  previous_actual_requests=last.get('actual_requests'),previous_actions=last.get('actions')))
                if stop():return dict(last,status='paused')
                time.sleep(3)
            if automatic_zero_retry:
                write(marker,dict(waiting=True,pid=os.getpid(),reason='bounded zero-start cooldown; no model or GUI replay'))
                for _ in range(20):
                    if stop():return dict(last,status='paused')
                    time.sleep(3)
        attempt+=1
        target=attempts/('attempt-%03d'%attempt)
        assert not target.exists(), 'existing attempt must be reconciled before recovery'
        write(marker,dict(waiting=False,pid=os.getpid(),reason='fresh isolated engineering attempt',attempt=attempt))
        result=raw(config,clients,environments,task,target,purpose,version,stop)
        write(attempts/('result-%03d.json'%attempt),result)
        terminal_model=any(token in str(result.get('error','')).lower() for token in ('model transport failed','incomplete model output','provider reported network failure','model returned incomplete json','wall-time limit reached','all-role model request limit reached'))
        if result['status']!='engineering_failure' or 'budget' in str(result.get('error','')).lower() or terminal_model:
            for name in ('episode','model','provisioning-result.json'):
                source=target/name;dest=case/name
                if source.exists():
                    assert not dest.exists()
                    try:dest.symlink_to(source.relative_to(case),target_is_directory=source.is_dir())
                    except OSError as error:
                        if os.name!='nt' or getattr(error,'winerror',None)!=1314:raise
                        if source.is_dir():shutil.copytree(source,dest)
                        else:shutil.copy2(source,dest)
            if pending.exists():pending.rename(case/'engineering-resolved.json')
            write(marker,dict(waiting=False,pid=os.getpid(),reason='attempt complete'))
            return result
        last=result
        last_epoch=epoch_file.stat().st_mtime_ns if epoch_file.exists() else None
        write(pending,dict(task_id=task['task_id'],purpose=purpose,attempt=attempt,
                           status='pending_engineering_repair',last_result=result,
                           original_grade=None,task_not_skipped=True))
