#!/bin/sh
# From the controller on example-host. Run prepare, smoke, offline and probe before formal.
set -eu
umask 077
cd /EXAMPLE_WORKSPACE/motivation-classics-20261220
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:.. DELTA_NODE=/EXAMPLE_WORKSPACE/delta2-evo-pilot-20261214/assets/node/bin/node
C=v4d2-controller-20261227
mode=${1:-formal}
case "$mode" in prepare|smoke|offline|probe|formal) ;; *) echo "Unsupported stage" >&2; exit 2 ;; esac
python3 -IB - "$mode" <<'SEAL'
import sys, hashlib, json
from pathlib import Path
C=Path.cwd()/'v4d2-controller-20261227'
expected={"initial_proof.py":"e6d85848679f4c7c0987f3503d775522bf6c01571aa7ecfa158f619f6efa62a2","prepare.py":"dd05df24d5f2c5b66825b35b58ef1c771b9779febe7d1afb8f7d1b7c127b4703","run.py":"35e92795b5f9ba0d2dc2d530182c95eb243ce41c35dbe1c84b40d7e3e8404d92","swe_backend.py":"55b6a3c5c92d3ea61ebb85d4ccea59a81c3df4f8011706fdcc4823d7533a5c90","tba_backend.py":"5bd87c59a605949f1fe9139fb222c1f101fdb0c8a8079cc5758330f9bc046d07","transport.py":"e764e362b15fbce5c3b5d18189736e4fad6f2768620cf9a6a66d84b29762fef0","v4d2_backend.py":"7f54df6ceadb0eb60119fa26f6476a152b21dc61efeff61c3d201bb922fe72de"}
if not (C.resolve()==C and {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in C.glob('*.py') if p.resolve()==p}==expected):
    raise RuntimeError('controller changed')
sys.path.insert(0,str(C))
from prepare import (require, sha, serial, load, ROOT, CTRL, COUNTS, MANIFEST, ALLOW, OLD_PLANS,
                     check_plan, fingerprint, roster, allowlist, seed_lock)
require(CTRL==C and Path.cwd()==ROOT, 'wrong controller')
def digest(o):return sha(serial(o))
def read(f):return json.loads(load(f))
def ready(directory):
    require(not any((directory/k).exists() for k in ('DRAIN','USER-STOP','HOLD','PAID_START_HOLD','STOP')), 'held '+str(directory))
ready(C)
ready(ROOT)
manifest=read(C/MANIFEST)
source=manifest['source']
fingerprint(source)
slots=allowlist()
print('Verified controller and release',source, 'allowlist',ALLOW)
if sys.argv[1]!='formal':sys.exit(0)
cohort={}
tasks=set()
seen=set()
for label in ('swe0','swe1','tba'):
    b=ROOT/('v4d2-'+label+'-20261227')
    require(b.resolve()==b and not (b/'started.json').exists() and not (b/'runs').exists(),'existing deployment')
    ready(b)
    p=read(b/'backend-plan.json')
    r=read(b/'verified.json')
    c=read(b/'connection.json')
    check_plan(p,p['id'])
    require(p['experiment']==b.name and p['v4']==source and p['manifest']==sha(load(C/MANIFEST)) and
            p['method']=='delta_v4d2' and p['arms']==['delta_v4'] and p['turns']==200,'release or method')
    require(p['cfg']==dict(model='deepseek-flash',group='DeepSeek official',account_reasoning=False) and
            p['temperature']['delta_v4']==1.2 and p['auxiliary_temperature']==.3,'API or temperature')
    require(p['workers']==(4 if label=='tba' else 2) and p['api_slots']*2==p['workers'],'workers/API')
    require(r['offline'] and r['plan']==p['id'] and r['physical']==0 and r['code']==expected,'preflight failed')
    require(len(r['checks'])==len(r['first'])==len(p['points']) and p['repeats']*len(r['checks'])==50 and
            {x['point'] for x in r['checks']}==set(r['first'])=={x['id'] for x in p['points']},'incomplete proof')
    require(p['allowlist']==ALLOW and p['jobs']==roster(label,p['points']) and len(p['jobs'])==COUNTS[label],
            'slot drift')
    require(p['reference_plan']==OLD_PLANS[label] and
            r['seed_lock']==p['seed_lock']==seed_lock(label,p['points'],p['jobs'],p['cfg']),'seed drift')
    require(c['proof']==digest(r) and c['route']['peer']=='offline-peer-8.invalid' and
            c['route']['fallback'] is False and len(c['route']['origins'])==2,'route drift')
    cohort[b.name]=digest(r)
    tasks.update(x['task'] for x in p['points'])
    seen.update((x['point'],x['repeat']) for x in p['jobs'])
    print(b.name,p['id'],len(p['points']),len(p['jobs']),'matched seeds',p['seed_lock'],c['route']['peer'],c['route']['tls'])
require(len(tasks)==20 and seen==slots and len(seen)==100, 'incomplete paired sample')
with (C/'approved.json').open('x') as f:json.dump(cohort,f)
SEAL
if [ "$mode" = prepare ]; then
  exec python3 -IB "$C/prepare.py"
fi
for label in swe0 swe1 tba; do
  py=/EXAMPLE_WORKSPACE/motivation-formal-20261219/runtime/bin/python
  if [ "$label" = tba ]; then py=/EXAMPLE_WORKSPACE/delta-r9-20261216/venv/bin/python; fi
  (cd "v4d2-$label-20261227"
   if [ "$mode" = formal ]; then
     nohup "$py" -Bu "../$C/run.py" formal > "formal-$(date +%s).log" 2>&1 </dev/null & echo "$label $!"
   else
     "$py" -Bu "../$C/run.py" "$mode"
   fi
  )
done
