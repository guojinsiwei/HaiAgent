from pathlib import Path
import json,gzip,subprocess,sys
d=Path(__file__).resolve().parent
sys.path.insert(0,str(d.parent/'rollout-metrics-20261227'))
from metrics import load
data,_=load()
pairs=[(v['delta_v4']['folder'],v['delta_v4']['observations']) for b in data.values() for v in b.values() if all(x['actions'] for x in v.values())]
extractor=(d.parent/'rollout-metrics-20261227'/'extract.py').read_bytes().split(b'def steps(')[0]
p=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-o','StrictHostKeyChecking=yes','research-host.invalid',
    'cd /EXAMPLE_WORKSPACE/motivation-classics-20261220 && python3 -B -'],
    input=b'PATHS='+repr(pairs).encode()+b'\n'+extractor+(d/'admission.py').read_bytes(),
    stdout=subprocess.PIPE,check=True)
res=json.loads(gzip.decompress(p.stdout))
assert len(res)==len(pairs)
for b in data.values():
    for slot in b.values():
        x=slot['delta_v4']
        if x['folder'] in res:assert x['actions'][0]==res[x['folder']]['accepted']
print('verified',len(res))
(d/'planning.json.gz').write_bytes(p.stdout)
