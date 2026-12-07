from pathlib import Path
import tarfile, json, hashlib, sys, subprocess
R=Path(__file__).resolve().parent
OLD=Path('/mnt/sdb/home/lizh639/tb2-hld-v9-failed8-20261022')
NEW=Path('/mnt/sdb/home/lizh639/thld-longcli3-20261125')
tasks=['chess-best-move','gcode-to-text','polyglot-c-py']
images=[]
for task in tasks:
    doc=json.loads(subprocess.check_output(['docker','image','inspect','alexgshaw/'+task+':20251031']))[0]
    cfg=doc['Config']
    content=dict(rootfs=doc['RootFS'],arch=doc['Architecture'],os=doc['Os'],config={k:cfg.get(k) for k in ('Cmd','Entrypoint','Env','WorkingDir','User','Volumes','ExposedPorts','Healthcheck')})
    fingerprint=hashlib.sha256(json.dumps(content,sort_keys=True).encode()).hexdigest()
    baseline=next((OLD/'jobs').glob('*'+task+'/*/agent/image-check.json'))
    expected=json.loads(baseline.read_text())['signature']['images']['main']
    assert expected==[fingerprint], 'Actual task filesystem/config changed: '+task
    images.append(dict(task=task,image_id=doc['Id'],fingerprint=fingerprint,historical_source=str(baseline)))
    assert (OLD/'dependency-cache'/task/'ready.json').exists()
with tarfile.open(R/'runtime.tar.gz','w:gz',dereference=True) as t:
    t.add(NEW/'thld',arcname='thld')
    t.add('/mnt/sdb/home/lizh639/longcli-hld-full20-triple-20261022/runtime/node',arcname='node')
    t.add(R/'entry.mjs',arcname='thld-entry.mjs')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
(R/'ready.json').write_text(json.dumps(dict(tasks=tasks,images=images,runtime_sha256=sha(R/'runtime.tar.gz'),paid_calls=0),indent=2))
