"""Repair an unused Android mountpoint and preserve the zero-call failed probe."""
import json,os,signal,subprocess,time
from pathlib import Path
R=Path(__file__).resolve().parent
state=json.loads((R/'status.json').read_text());pid=state['pid']
args=Path('/proc',str(pid),'cmdline').read_bytes().split(b'\0')
assert str(R/'dispatch.py').encode() in args,'Unexpected dispatcher PID'
os.kill(pid,signal.SIGSTOP)
(R/'dispatcher-before-repair.json').write_text(json.dumps(state,indent=2))
root=R/'environments/androidworld';out=root/'preflight/androidworld/suz/androidworld-AudioRecorderRecordAudio'
record=json.loads((out/'deployment.json').read_text())
assert record['status']=='engineering_failure' and 'read-only file system' in record['error']
assert not (out/'cost-ledger.jsonl').exists() and not (out/'controller.json').exists()
archive=root/'preflight-history'/str(time.time_ns())
assert out.resolve().is_relative_to(R.resolve()) and archive.resolve().is_relative_to(R.resolve())
archive.parent.mkdir(exist_ok=True);out.rename(archive)
(root/'SUZ').mkdir(exist_ok=True)
python=R.parent/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
with (R/'logs/preflight-100-mount-fixed.log').open('x') as f:
    child=subprocess.Popen([str(python),'-u',str(R/'run_job.py'),'--job','100','--preflight'],cwd=R,stdout=f,stderr=f,start_new_session=True)
receipt=dict(time=time.time(),dispatcher_paused=pid,probe_pid=child.pid,preserved=str(archive),paid_calls=0,repair='Create /campaign/SUZ mountpoint before read-only parent mount')
(R/'mount-repair.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
