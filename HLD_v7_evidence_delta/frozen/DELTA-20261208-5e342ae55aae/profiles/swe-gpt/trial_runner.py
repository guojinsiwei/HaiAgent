"""Record Harbor ownership/exit outside Harbor; never retry a child process."""
import os
import subprocess
import sys
from pathlib import Path
from recovery import process_identity
from storage import atomic_json



def select_gpt_account(root, job, env):
    if env.get('ENTRY_ACCEPTANCE') == '1' and env.get('CAMPAIGN_BUDGET_REQUIRED') != '1':
        env.pop('RELAYCORE_API_KEY', None)
        return None
    if env.get('CAMPAIGN_BUDGET_REQUIRED') != '1' or not job:
        raise RuntimeError('Paid GPT trial lacks its budget identity')
    import stat, re
    path = Path.home()/'.config/hld-benchmark-credentials/relaycore-gpt-ab40.key'
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'r') as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
            raise RuntimeError('GPT experiment credential ownership or mode mismatch')
        key = f.read().strip()
    if not re.fullmatch(r'sk-afd[A-Za-z0-9_-]+ab40', key):
        raise RuntimeError('GPT experiment credential identity mismatch')
    env['RELAYCORE_API_KEY'] = key
    return 'relaycore-gpt-ab40'

def run(command, root, attempt, popen=subprocess.Popen):
    if not attempt or any(c not in '0123456789abcdef' for c in attempt):
        raise ValueError('Explicit attempt ID required')
    path=Path(root)/'attempts'/(attempt+'.json')
    if path.exists():raise RuntimeError('Attempt already has a runner receipt')
    receipt=dict(schema_version=1,attempt_id=attempt,state='admitted',runner=process_identity(os.getpid()))
    atomic_json(path,receipt)
    try:
        env = os.environ.copy()
        account = select_gpt_account(Path(root), env.get('CAMPAIGN_BUDGET_JOB'), env)
        if account:
            receipt['gpt_account'] = account
            atomic_json(path,receipt)
        child=popen(command,stdin=subprocess.DEVNULL,env=env)
    except Exception as error:
        atomic_json(path,{**receipt,'state':'launch_failed','harbor_exit':127,'error_type':type(error).__name__})
        raise
    # If this write fails, keep waiting for the paid process; never kill or replay it.
    receipt.update(state='running',harbor=process_identity(child.pid))
    try:atomic_json(path,receipt)
    except OSError:pass
    code=child.wait()
    atomic_json(path,{**receipt,'state':'completed','harbor_exit':code})
    return code


if __name__=='__main__':
    raise SystemExit(run(sys.argv[1:],Path(__file__).resolve().parent,os.environ['PAIRED_ATTEMPT_ID']))
