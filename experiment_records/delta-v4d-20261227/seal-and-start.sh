set -eu
umask 077
cd /EXAMPLE_WORKSPACE/motivation-classics-20261220
python3 -B - <<'SEAL'
from pathlib import Path
import json, hashlib
from collections import Counter
def sha(b):return hashlib.sha256(b).hexdigest()
def read(f):return json.loads(f.read_bytes())
def digest(o):return sha(json.dumps(o,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode())
C=Path('v4d-controller-20261227')
expected={"initial_proof.py":"b67b4601f2b6a61eaad9f05df57b9b0187c8f2446706db5de033223b2db5b2ed","prepare.py":"63e71ff4da6aa3e78c91cc2f5d6a68d34f15c287666a97066e45160b20015319","run.py":"3d5f082e07c16490745ed9971f63c932acfee87f3e5a3406b0a0820cf4eee4cc","swe_backend.py":"8f43f3a59ae8b54074ba92772b2704a51e6c066597372d2a55be7efbddd224cd","tba_backend.py":"cdb903bc9f2fa1c1793e4f85fec51973d87b490a336c035e0f78a655b48f12c3","transport.py":"f3e63a67401f13306987331e6381a86f6c60a22a027f217647dc72e0ea1bb68f","v4d_backend.py":"74723345e10275b13786e3a52fd92e3cce0dbf6860bb02e5b6074c487b525eed"}
assert {p.name:sha(p.read_bytes()) for p in C.glob('*.py')}==expected
cohort={}
tasks=set()
for label in ('swe0','swe1','tba'):
 b=Path('v4d-'+label+'-20261227')
 assert not (b/'started.json').exists() and not (b/'runs').exists()
 for x in (b,C,Path.cwd()):assert not any((x/k).exists() for k in ('DRAIN','USER-STOP','HOLD','PAID_START_HOLD','STOP'))
 p=read(b/'backend-plan.json')
 r=read(b/'verified.json')
 c=read(b/'connection.json')
 assert p['v4']=='7a6bb7b30210f976fd4a775a1048133594f95551e1b1bfd68de3163fd636afa8'
 assert p['method']=='delta_v4d' and p['arms']==['delta_v4'] and p['turns']==200
 assert p['cfg']['model']=='deepseek-flash' and p['cfg']['group']=='DeepSeek official'
 assert p['temperature']['delta_v4']==1.2 and p['auxiliary_temperature']==.3
 assert p['workers']==(4 if label=='tba' else 2) and p['api_slots']*2==p['workers']
 assert r['offline'] and r['plan']==p['id'] and r['physical']==0 and r['code']==expected
 assert len(r['checks'])==len(r['first'])==len(p['points']) and p['repeats']*len(r['checks'])==50
 assert c['proof']==digest(r) and c['route']['peer']=='offline-peer-8.invalid' and c['route']['fallback'] is False and len(c['route']['origins'])==2
 cohort[b.name]=digest(r)
 tasks.update(x['task'] for x in p['points'])
 print(b.name,p['id'],len(p['points']),p['repeats'],c['route']['peer'],c['route']['tls'])
assert len(tasks)==20
with (C/'approved.json').open('x') as f:json.dump(cohort,f)
SEAL
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:.. DELTA_NODE=/EXAMPLE_WORKSPACE/delta2-evo-pilot-20261214/assets/node/bin/node
C=v4d-controller-20261227
for label in swe0 swe1 tba; do
  py=/EXAMPLE_WORKSPACE/motivation-formal-20261219/runtime/bin/python
  if [ "$label" = tba ]; then py=/EXAMPLE_WORKSPACE/delta-r9-20261216/venv/bin/python; fi
  (cd "v4d-$label-20261227"
   nohup "$py" -Bu "../$C/run.py" formal > "formal-$(date +%s).log" 2>&1 </dev/null & echo "$label $!"
  )
done
