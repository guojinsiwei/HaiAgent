"""Snapshot diagnostic files only; never change experiment state or invoke models."""
from pathlib import Path
import collections, datetime, hashlib, json, tarfile, tempfile

P = Path('/data/share/lizh639')
A = Path(tempfile.mkdtemp(prefix='yz-review-20261030-'))
def read(p):
    try: return json.loads(p.read_text())
    except (OSError, ValueError): return {}
comparison = read(P/'gui-priority-repair-20261030/comparison.json')
selected = {r['source']: r for r in comparison['rows'] if r['method']=='YZ'}
candidates = set(selected)
for release in ['yz-priority-repair-20261030', 'yz-frame-repair-20261030', 'yz-form-repair-20261030']:
    for b in ['osworld','webarena_verified']:
        candidates.update(str(p) for p in (P/release/'environments'/b/'runs/suz').glob('*') if p.is_dir())
names = ['controller.json','agent.jsonl','result.json','worker-status.json','official-eval.json',
         'cost-ledger.jsonl','observation-events.jsonl','execution.json']
index = []
for n, source in enumerate(sorted(candidates)):
    src=Path(source); parts=src.parts; release=parts[4]; b=parts[6]; tid=src.name
    dst=A/'attempts'/release/b/tid; dst.mkdir(parents=True)
    files=[]
    for name in names:
        p=src/name
        if not p.is_file(): continue
        with p.open('rb') as f: data=f.read(p.stat().st_size)
        if name.endswith('.jsonl') and data and not data.endswith(b'\n'): data=data[:data.rfind(b'\n')+1]
        (dst/name).write_bytes(data)
        files.append(dict(name=name,bytes=len(data),sha256=hashlib.sha256(data).hexdigest()))
    cfg=read(src/'run-config.json')
    keep=['solver_model','mode','route_execution','hld_controls','reliable_evidence','hld_critic',
          'planner_contract','adaptive_recovery','active_verification','monitor_every','route_window',
          'budget_cny','max_steps','max_requests','context_budget','role_max_tokens']
    (dst/'config.json').write_text(json.dumps({k:cfg[k] for k in keep if k in cfg},indent=2))
    index.append(dict(source=source,release=release,benchmark=b,task=tid,local=str(dst.relative_to(A)),
                      selected=source in selected,comparison=selected.get(source),files=files))
(A/'index.json').write_text(json.dumps(index,indent=2))
(A/'comparison.json').write_text(json.dumps(comparison,indent=2))
manifest=dict(captured_at=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),
              attempts=len(index),selected=sum(x['selected'] for x in index),
              releases=dict(collections.Counter(x['release'] for x in index)),
              bytes=sum(f['bytes'] for x in index for f in x['files']),
              note='Read-only source snapshot. Live/interrupted logs may be partial. No models, queue or budget changes.')
(A/'manifest.json').write_text(json.dumps(manifest,indent=2))
archive=Path(str(A)+'.tar.gz')
with tarfile.open(archive,'w:gz') as t: t.add(A,arcname='snapshot')
print(json.dumps(dict(archive=str(archive),archive_bytes=archive.stat().st_size,**manifest)))
