"""Prove the WZ7 route and run an original verifier with zero model spend."""
import json
import os
from pathlib import Path
import subprocess
import uuid

import campaign
import route_probe

ROOT=Path(__file__).resolve().parent
TASK='sqlite-db-truncate'


def main():
    assert (ROOT/'image-admissions'/f'{TASK}.json').is_file()
    route_probe.probe()
    attempt=uuid.uuid4().hex
    row=dict(task=TASK,arm='recuris',job='wz7-royalcore-acceptance-'+attempt[:8],preflight_attempt_id=attempt)
    env={k:v for k,v in os.environ.items() if 'API_KEY' not in k}
    env.update(PYTHONPATH=str(ROOT)+':'+str(ROOT/'dependencies'),PYTHONDONTWRITEBYTECODE='1',PAIRED_TASK=TASK,
               PAIRED_ATTEMPT_ID=attempt,PAIRED_PROXY_URL='http://127.0.0.1:1',ENTRY_ACCEPTANCE='1')
    with (ROOT/f'wz7-native-probe-{attempt[:8]}.log').open('xb') as log:
        proc=subprocess.run(campaign.command(row,True),env=env,cwd=ROOT,stdin=subprocess.DEVNULL,
                            stdout=log,stderr=log,timeout=360)
    result=campaign.trial(row,True)
    print('native verifier',proc.returncode,result,flush=True)
    assert proc.returncode==0 and result.get('engineering_clean')
    (ROOT/'WZ7-NATIVE-VERIFIED.json').write_text(json.dumps(dict(paid_calls=0,trial=result))+'\n')


if __name__=='__main__':
    main()
