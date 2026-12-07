"""Freeze the local YZ source release; no network, deployment or inference."""
from pathlib import Path
import datetime,hashlib,json
P=Path(__file__).resolve().parents[1];B=P.parent/'KaM-critic-repair-hints-20261030'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
checked=[]
for folder in ['src','python','vendor','frozen-hld-v8','config']:
    for source in sorted((B/folder).rglob('*')):
        if not source.is_file() or '__pycache__' in source.parts or source.suffix=='.pyc':continue
        target=P/source.relative_to(B)
        assert target.exists() and sha(source)==sha(target),str(target)
        checked.append(target.relative_to(P).as_posix())
for name in ['web_worker.py','browser_evidence.py','shopping_login.py']:
    assert sha(P/'integrations/webarena_verified'/name)==sha(P/'provenance'/name)
assert sha(P/'integrations/osworld/qemu_frame.py')==sha(P.parent/'gui-priority-repair-20261030/qemu_frame.py')
def write(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
sources=dict(version='0.6.0',algorithm_source=B.name,core_files_identical=len(checked),
    steps=['KaM-protocol-units-20261030','KaM-critic-conditions-20261030','KaM-critic-repair-hints-20261030'],
    evidence=['../yz-log-review-20261030/TARGETED_TEST_20261030.txt',
              '../yz-log-review-20261030/REPAIR_HINTS_TEST_20261030.txt'],
    web_runtime_source='/data/share/lizh639/yz-form-repair-20261030/environments/webarena_verified/harness',
    os_frame_source='../gui-priority-repair-20261030/qemu_frame.py',
    artifact_note='Runtime source cache is provenance only; current local validation does not assert a new deployed environment preflight.')
write(P/'provenance/merge-sources.json',sources)
files={p.relative_to(P).as_posix():sha(p) for p in sorted(P.rglob('*')) if p.is_file() and
       '__pycache__' not in p.parts and '.git' not in p.parts and p.suffix not in ['.pyc','.zip','.gz'] and
       p.name!='release-manifest.json'}
manifest=dict(schema=1,name='YZ',version='0.6.0',state='local_release_tested_not_deployed',
    frozen_at=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),
    source=sources,files=files,model_calls_during_merge=0,
    limitations=['No new full-episode pass@1 evaluation','Runtime deployment requires isolated real-environment preflight'])
write(P/'release-manifest.json',manifest)
print(json.dumps(dict(version=manifest['version'],state=manifest['state'],files=len(files),core_files_identical=len(checked))))
