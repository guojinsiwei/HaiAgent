"""Side-by-side service and future-process adapter fixes; no host settings."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import time

ROOT=Path('/data/share/lizh639/jz-live-validation-20261104')

def main():
    web=ROOT/'webarena-lite-solver-glm-20261107'
    from build_service_v6 import build
    if not (web/'service-v6.py').exists():build(web)
    native=ROOT/'cua-lite-integration-20261107/cua-lite'
    matches=list(native.rglob('jz_startup.py'))
    assert len(matches)==1
    p=matches[0];source=p.read_text()
    if 'shared-cold-start-20261107' not in source:
        p.with_suffix('.before-engineering-v3.py').write_text(source)
        source=source.replace("SLOTS = Path('/tmp/jz-cua-reset-v2')", "SLOTS = Path('/data/share/lizh639/jz-live-validation-20261104/shared-cold-start-20261107')")
        source=source.replace('for i in range(3):','for i in range(1):').replace("('slot-%d.lock' % i)","'cold.lock'")
        compile(source,str(p),'exec');p.write_text(source)
    record={'at':time.time(),'host_settings_changed':False,'live_desktop_cap':8,
            'cold_start_slots_shared_across_benchmarks':1,'native_adapter':str(p)}
    (web/'maintenance/engineering-repair').mkdir(exist_ok=True)
    launch=web/'service-v6-launch.json'
    if not launch.exists():
        python=ROOT/'cua-lite-integration-20261107/env/bin/python'
        command=[str(python),'/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py',str(python),'-u',str(web/'service-v6.py'),str(web)]
        with (web/'service-v6.log').open('xb') as log:
            child=subprocess.Popen(command,cwd=web,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
                                   env=dict(os.environ,CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void'),start_new_session=True)
        record['service_pid']=child.pid;record['port']=21984;record['status']='candidate_not_activated'
        launch.write_text(json.dumps(record,indent=2))
    print(json.dumps(record))

if __name__=='__main__':main()
