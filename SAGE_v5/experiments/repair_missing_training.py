"""One authorized replacement attempt; preserve the failed run and learning history."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import matched_learning as campaign

TASK='d9b7c649-c975-4f53-88f5-940b29c47247'
OLD=f'learning/v5/round-04/train/{TASK}'
NEW=f'recovery/v5/{TASK}/attempt-001'

def save(name,value):campaign.save(ROOT/name,value)

def main():
    campaign.runner.configure()
    with (ROOT/'training-repair.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        original=campaign.read(ROOT/OLD/'result.json')
        grade=campaign.read(ROOT/OLD/'grade.json')
        assert original['calls']==original['actions']==original['tokens']==0
        assert grade['status']=='setup_error' and grade['wz7_cleanup_verified'] is True
        intent=ROOT/'jobs'/(hashlib.sha256(OLD.encode()).hexdigest()+'.json')
        job=dict(campaign.read(intent),out=NEW,category='v5.training-recovery')
        row=campaign.episode(job)
        save('training-recovery-map.json',{OLD:NEW})
        save('training-repair-status.json',dict(state='replacement_graded',at=time.time(),result=row,
             original=OLD,replacement=NEW,policy='original failure and historical skipped round preserved'))
        original_loader=campaign.load_trial
        def effective(out,arm):return original_loader(NEW if out==OLD else out,arm)
        campaign.load_trial=effective
        # Publish an independent effective count without racing the live coordinator's files.
        snapshot={}
        for arm in ('v4','v5'):
            valid=[];failed=[]
            for p in (ROOT/'learning'/arm).glob('round-*/train/*'):
                try:effective(str(p.relative_to(ROOT)),arm);valid.append(p.name)
                except Exception:failed.append(p.name)
            snapshot[arm]=dict(valid=len(set(valid)),failed=failed)
        save('training-coverage-with-recovery.json',snapshot)
        # At the original training barrier, use the explicit replacement mapping.
        # Already selected rounds are reloaded, never reevaluated or retroactively rewritten.
        while True:
            campaign.runner.check_stop()
            status=campaign.read(ROOT/'status.json')
            if status['state']=='finished':return
            if status['state']=='training_incomplete':
                with (ROOT/'learning.lock').open('a') as probe:
                    try:fcntl.flock(probe,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    except BlockingIOError:time.sleep(5);continue
                save('training-repair-status.json',dict(state='resuming_with_effective_training',at=time.time(),result=row))
                save('LAUNCHED-before-training-repair.json',campaign.read(ROOT/'LAUNCHED.json'))
                save('LAUNCHED.json',dict(pid=os.getpid(),start=(Path('/proc')/str(os.getpid())/'stat').read_text().split()[21],
                     argv=[sys.executable,__file__],at=time.time(),effective_training_map='training-recovery-map.json'))
                campaign.main()
                return
            if status['state'] in {'blocked','coordinator_exited','budget_wait'}:
                save('training-repair-status.json',dict(state='replacement_ready_campaign_needs_attention',at=time.time(),result=row,campaign=status));return
            time.sleep(15)

if __name__=='__main__':
    try:main()
    except Exception as exc:
        save('training-repair-status.json',dict(state='blocked',at=time.time(),error=type(exc).__name__,detail=str(exc)))
        raise
