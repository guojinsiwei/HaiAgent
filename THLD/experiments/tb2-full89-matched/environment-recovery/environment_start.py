"""Bounded host readiness and serialized cold starts; solver/scorer unchanged."""
import asyncio,fcntl,json,subprocess,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def wait_ready(timeout=120, probe=None, sleep=time.sleep, clock=time.monotonic):
    deadline=clock()+timeout;consecutive=0;checks=[]
    while clock()<deadline:
        start=clock()
        try:
            result=probe() if probe else subprocess.run(['docker','info','--format','{{.ServerVersion}}'],capture_output=True,text=True,timeout=min(10,max(.1,deadline-clock())))
            ok=result.returncode==0 and bool(result.stdout.strip()) and clock()-start<5
        except subprocess.TimeoutExpired:ok=False
        consecutive=consecutive+1 if ok else 0
        checks.append(dict(ok=ok,seconds=round(clock()-start,3)))
        if consecutive==3:return checks
        sleep(min(2,max(0,deadline-clock())))
    raise RuntimeError('Docker host readiness deadline exceeded; no model started')

def install(Trial,DockerEnvironment):
    original_prepare=Trial._prepare
    original_preflight=DockerEnvironment.preflight
    @classmethod
    def preflight(cls):
        wait_ready()
        return original_preflight()
    async def prepare(self):
        with (ROOT/'cold-start.lock').open('a') as lock:
            deadline=time.monotonic()+600
            while True:
                try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);break
                except BlockingIOError:
                    if time.monotonic()>=deadline:raise RuntimeError('Cold-start admission deadline exceeded')
                    await asyncio.sleep(1)
            receipt=dict(start=time.time(),installation_command_timeout_seconds=120,solver_seconds=7200,verifier_unchanged=True)
            try:
                receipt['host_checks']=await asyncio.to_thread(wait_ready)
                return await original_prepare(self)
            finally:
                receipt['end']=time.time()
                (self.paths.trial_dir/'environment-start.json').write_text(json.dumps(receipt,indent=2))
                fcntl.flock(lock,fcntl.LOCK_UN)
    DockerEnvironment.preflight=preflight
    Trial._prepare=prepare
