from pathlib import Path
import json,shutil,tarfile,io,hashlib,re
R=Path(__file__).resolve().parent
PREV=Path('/mnt/sdb/home/lizh639/thld-tb2-regression6-20261126')
BASE=Path('/mnt/sdb/home/lizh639/tb2-hld-recuris50-20261020')
TASKS=['regex-log','openssl-selfsigned-cert','password-recovery','portfolio-optimization','pytorch-model-recovery','headless-terminal']
assert not (R/'ready.json').exists()
source=json.loads((R/'source.json').read_text())
assert len(source)==6 and 'change' in source['core.mjs'] and 'auxiliaryMaxOutputTokens' in source['dsh.mjs']
for n in ['agents.py','entry.mjs','entry_harbor.py']:shutil.copy2(PREV/n,R/n)
campaign=(PREV/'campaign.py').read_text()
campaign=re.sub(r'^TASKS=.*$',lambda _: 'TASKS='+repr(TASKS),campaign,flags=re.M)
assert all(t in campaign for t in TASKS)
(R/'campaign.py').write_text(campaign)
rows=[]
for task in TASKS:
    p=next((BASE/'jobs').glob('*hld*'+task+'/*/result.json'))
    native=json.loads(p.read_text())
    assert native['verifier_result']['rewards']['reward']==1 and not native.get('exception_info')
    assert (BASE/'dependency-cache'/task/'ready.json').exists()
    rows.append(dict(task=task,trial=str(p.parent),reward=1,usage=json.loads((p.parent/'agent/live/shared-state.json').read_text())))
(R/'historical.json').write_text(json.dumps(rows,indent=2))
replaced=[]
with tarfile.open(PREV/'runtime.tar.gz','r:gz') as old,tarfile.open(R/'runtime.tar.gz','w:gz') as new:
    for member in old:
        name=member.name
        if name.startswith('thld/src/') and name[len('thld/src/'):] in source:
            key=name[len('thld/src/'):];data=source[key].encode();member.size=len(data)
            new.addfile(member,io.BytesIO(data));replaced.append(key)
        else:new.addfile(member,old.extractfile(member) if member.isfile() else None)
assert sorted(replaced)==sorted(source)
with tarfile.open(R/'runtime.tar.gz') as package:
    for name,text in source.items():assert package.extractfile('thld/src/'+name).read()==text.encode()
protocol=json.loads((PREV/'ready.json').read_text())
protocol.update(tasks=TASKS,method='THLD with evidenced route changes and bounded failed-route summaries',model='deepseek-flash',provider='taotoken',source_sha256={name:hashlib.sha256(text.encode()).hexdigest() for name,text in source.items()},runtime_sha256=hashlib.sha256((R/'runtime.tar.gz').read_bytes()).hexdigest(),historical_successes=6,automatic_paid_retries=False)
(R/'ready.json').write_text(json.dumps(protocol,indent=2))
print(json.dumps(dict(ready=True,tasks=TASKS,source_modules_verified=len(replaced),paid_calls=0)))
