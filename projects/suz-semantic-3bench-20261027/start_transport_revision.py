import json,subprocess,time
from pathlib import Path
R=Path(__file__).resolve().parent
assert not (R/'transport-revision-start.json').exists()
with (R/'logs/android-transport-revision.log').open('a') as f:
    p=subprocess.Popen(['python3','-u',str(R/'rollout_android_transport.py')],cwd=R,stdout=f,stderr=f,start_new_session=True)
v=dict(pid=p.pid,time=time.time(),model_calls=0);(R/'transport-revision-start.json').write_text(json.dumps(v,indent=2));print(json.dumps(v))
