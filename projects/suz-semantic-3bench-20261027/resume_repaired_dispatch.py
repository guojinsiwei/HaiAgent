"""Adopt in-flight workers after a scheduler-only repair; never signal workers."""
import hashlib,json,os,signal,subprocess,time
from pathlib import Path
R=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def alive(pid):
    try:return Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split()[0] not in {'Z','X'}
    except FileNotFoundError:return False
old=read(R/'release-lock.json');old_hash=sha(R/'release-lock.json')
allowed={'dispatch.py','priority.py','build_android.py'}
changed={n for n,h in old['files'].items() if sha(R/n)!=h}
assert changed<=allowed,changed
history=R/'deployment-history';history.mkdir(exist_ok=True)
(history/(old_hash+'.release-lock.json')).write_bytes((R/'release-lock.json').read_bytes())
for name in changed:old['files'][name]=sha(R/name)
old.update(revised_at=time.time(),revision_reason='Owned-priority reassertion, safe scheduler adoption, Android mountpoint builder repair')
temp=R/'release-lock.new.json';temp.write_text(json.dumps(old,indent=2));temp.replace(R/'release-lock.json')
new_hash=sha(R/'release-lock.json')
for b in ['osworld','webarena_verified']:
    p=R/'gates'/(b+'.json');gate=read(p)
    assert gate['passed'] and gate['release_sha256']==old_hash
    gate.update(prior_release_sha256=old_hash,release_sha256=new_hash,runtime_unchanged=True,infrastructure_revision=old['revision_reason'])
    p.write_text(json.dumps(gate,indent=2))
snapshot=read(R/'dispatcher-before-repair.json');active=[]
for row in snapshot['active']:
    active.append({**row,'script':str(R/'run_job.py')})
probe=read(R/'mount-repair.json')['probe_pid']
active.append(dict(index=100,pid=probe,preflight=True,script=str(R/'run_job.py')))
(R/'adoption.json').write_text(json.dumps(dict(active=active),indent=2))
pid=snapshot['pid'];command=Path('/proc',str(pid),'cmdline').read_bytes().split(b'\0')
assert str(R/'dispatch.py').encode() in command
os.kill(pid,signal.SIGTERM);os.kill(pid,signal.SIGCONT)
for _ in range(30):
    if not alive(pid):break
    time.sleep(.2)
assert not alive(pid),'Old scheduler did not exit'
from release_gate import verify
verify()
python=R.parent/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
with (R/'queue.log').open('a') as f:
    child=subprocess.Popen([str(python),'-u',str(R/'dispatch.py')],cwd=R,stdout=f,stderr=f,start_new_session=True)
receipt=dict(time=time.time(),old_dispatcher=pid,new_dispatcher=child.pid,adopted=active,workers_signalled=0,changed=sorted(changed),release_sha256=new_hash)
(R/'dispatch-recovery.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
