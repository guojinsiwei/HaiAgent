from pathlib import Path
from hashlib import sha256
import json, re, zipfile

record = Path(__file__).resolve().parent
workspace = record.parents[1]
project = workspace / "delta2_v2_v8p"
checks = json.loads((record/"results.json").read_bytes())
digest = lambda data: sha256(data).hexdigest()
compact = lambda obj: json.dumps(obj, separators=(',',':')).encode()
files = {}
for p in sorted(project.rglob('*')):
    if p.is_dir():
        continue
    assert not p.is_symlink()
    name = p.relative_to(project).as_posix()
    assert (name in ('README.md','package.json') or
            re.fullmatch(r'(?:src|scripts|verification)/[a-z0-9.-]+\.mjs|profiles/(?:incumbent|tb2-gpt)\.json|verification/results\.json',name)), name
    files[name]=p.read_bytes()
    assert not re.search(rb'sk-[a-zA-Z0-9_-]{28,}|-----BEGIN [A-Z ]*PRIVATE KEY-----',files[name]),name
assert files['verification/results.json']==(record/'results.json').read_bytes()
mods = [(Path(k).name,digest(data)) for k,data in files.items() if k.startswith('src/')]
assert digest(compact(mods))==checks['source']
policy=json.loads(files['profiles/incumbent.json'])
assert digest(compact(dict(sorted(policy.items()))))==checks['policyId']
assert policy==json.loads((record.parent/'desktop-delta2-20261214/v8p-plan.json').read_bytes())['policies']['incumbent']
files['SHA256SUMS']=''.join(f'{digest(data)}  {name}\n' for name,data in files.items()).encode()
title='Delta2-v2-v8p-20261214-'+checks['source'][:12]
target=record/(title+'.zip')
with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
    for name,data in files.items():
        z.writestr(title+'/'+name,data)
with zipfile.ZipFile(target) as z:
    assert not z.testzip() and len(z.namelist())==len(files)
    for name,data in files.items():
        assert z.read(title+'/'+name)==data
    z.extractall(record/'check')
print(target.name,len(files),target.stat().st_size,digest(target.read_bytes()))
