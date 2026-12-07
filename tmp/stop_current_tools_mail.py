"""Disable only this experiment's SMTP watcher; never inspect its credentials."""
import json,os,signal,time
from pathlib import Path
root=Path('/var/tmp/longcli-dh-tools-execution-repair3-20261008')
p=root/'notification-launch.json'
prior=json.loads(p.read_text()) if p.exists() else {}
pid=prior.get('pid');stopped=False
if isinstance(pid,int) and pid>1:
 proc=Path('/proc')/str(pid)
 if proc.exists():
  assert proc.stat().st_uid==os.getuid()
  args=(proc/'cmdline').read_bytes()
  assert str(root).encode() in args and b'experiment_mail.py' in args
  os.kill(pid,signal.SIGTERM);stopped=True
policy={'enabled':False,'reason':'user_disabled','time':time.time(),'model_calls':0}
(root/'notifications-disabled.json').write_text(json.dumps(policy))
(root/'notification-health.json').write_text(json.dumps(dict(policy,state='disabled_by_user')))
print(json.dumps({'notifications':'disabled','owned_watcher_signalled':stopped,'model_calls':0}))
