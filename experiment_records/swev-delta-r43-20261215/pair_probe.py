"""Offline paired DSH and Critic test with the R4.3 scripted Responses fixture."""
import json, os, sys, subprocess, tempfile
from functools import partial
from pathlib import Path
from delta2_evo.datasets.host import bind, image_id, invoke
from delta2_evo.verification.critic_fixture import local
from pair_solver import _run, job_for, ROOT


def test(arm, image):
    job=job_for('c'*64,'fixture__fixture-1',arm)
    root=Path(tempfile.mkdtemp(prefix='mock-'+arm+'-',dir=ROOT))
    print('fixture',root,flush=True)
    work=root/'work';work.mkdir()
    ref=root/'ref';ref.mkdir()
    subprocess.run(['git','init','--quiet',str(work)],check=True)
    (work/'sample.py').write_text('def call(values): return "present" if values else "empty"\n')
    subprocess.run(['git','add','sample.py'],cwd=work,check=True)
    subprocess.run(['git','-c','user.name=Fixture','-c','user.email=fixture@example.invalid',
                    '-c','commit.gpgSign=false','commit','-qm','base'],cwd=work,check=True)
    (work/'.git').rename(ref/'index')
    (work/'EVO_TASK.md').write_text('The function sample.call must return empty for an empty list and present otherwise.')
    audit=root/'audit';audit.mkdir()
    def solve(spec):
        return _run(job=job,spec=spec,directory=audit,offline=False,
                    gate=partial(local,correct=True,repair=False))
    invoke(solve,job,image,['--network','none',*bind(work,'/testbed',False),
                            *bind(ref/'index','/opt/evo-base')],'/testbed')
    pin=json.loads((audit/'pair-identity.json').read_bytes())
    events=[json.loads(line) for line in next((audit/'kz').glob('*.jsonl')).read_bytes().splitlines()]
    reviews=[r for r in events if r['event']=='critic_review']
    results=[json.loads(line) for line in (audit/'review-execution.jsonl').read_bytes().splitlines()]
    print(arm,'loaded',pin['source'][:12],pin['sourceCount'],pin['roleConfig'],
          'reviews',[(r['accepted'],len(r['receipts'])) for r in reviews],flush=True)
    if (pin['source']!=job['source'] or pin['roleConfig']['monitorEnabled']!=(arm=='delta') or
        not reviews or not reviews[-1]['accepted'] or len(reviews[-1]['receipts'])!=2 or
        [r['code'] for r in results]!=[0,0] or any(r['image']!=image for r in results)):
        raise RuntimeError('mock review failed: '+arm)


if __name__=='__main__':
    os.umask(0o077)
    image=image_id(sys.argv[1] if len(sys.argv)>1 else 'swev35-frozen.local/pydata-xarray-7229:20261208')
    for arm in ('delta','r43'):test(arm,image)
    print('PAIR_MOCK_OK')
