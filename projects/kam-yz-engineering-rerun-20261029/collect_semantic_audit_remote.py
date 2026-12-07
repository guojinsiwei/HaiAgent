"""Read-only, bounded-file snapshots of the current cohort and its real attempts."""
from pathlib import Path
import collections,datetime,hashlib,json,tarfile,time
P=Path('/data/share/lizh639');N=P/'kam-yz-engineering-rerun-20261029'
roots=[P/name for name in ['kam-matched100-20261029','kam-repair-run-20261029','kam-stability-rollout-20261029',N.name,'kam-yz-login-repair-20261030']]
stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S');A=P/('yz-semantic-audit-'+stamp);A.mkdir()
def read(path):
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return {}
def save(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2))
jobs=read(N/'jobs.json');queue=read(N/'queue-state.json');index=[];cohort=[]
names=['controller.json','agent.jsonl','result.json','execution.json','worker-status.json',
    'observation-events.jsonl','agent-input.json','official-eval.json','cost-ledger.jsonl','agent_response.json']
flags=['solver_model','model','mode','structured_context','route_execution','hld_controls','reliable_evidence',
    'hld_critic','planner_contract','adaptive_recovery','active_verification','require_final_answer','critic_backend',
    'monitor_every','route_window','budget_cny','max_steps','max_input_tokens','role_max_tokens','context_budget','gui_sync']
for job,task in enumerate(jobs):
    b=task['benchmark'];tid=task['task'];attempts=[]
    candidates=[(root,root/'environments'/b/'runs/suz'/tid,'current_directory') for root in roots]
    for root in roots[-2:]:
        for history in ['nine-budget-prior-attempts','web-budget-mount-failed-attempts','os-ready-failed-attempts']:
            for path in [root/'history'/history/b/tid,root/'history'/history/tid]:
                if path.exists():candidates.append((root,path,history))
    seen=set()
    for root,source,kind in candidates:
        if not source.is_dir() or source.resolve() in seen:continue
        seen.add(source.resolve())
        relative=Path('attempts')/b/tid/(root.name+'--'+kind)
        dest=A/relative;dest.mkdir(parents=True)
        files=[]
        for name in names:
            p=source/name
            if not p.is_file():continue
            size=p.stat().st_size
            with p.open('rb') as stream:data=stream.read(size)
            # Keep complete JSONL records at a fixed byte boundary for live files.
            if name.endswith('.jsonl') and data and not data.endswith(b'\n'):data=data[:data.rfind(b'\n')+1]
            (dest/name).write_bytes(data)
            files.append(dict(name=name,bytes=len(data),sha256=hashlib.sha256(data).hexdigest()))
        cfg=read(source/'run-config.json');save(dest/'run-config-audit.json',{k:cfg[k] for k in flags if k in cfg})
        release=root/'release-lock.json'
        result=read(dest/'result.json');controller=read(dest/'controller.json')
        row=dict(job=job,benchmark=b,task=tid,release=root.name,kind=kind,source=str(source),local=str(relative),
            score=result.get('official_score'),agent_status=result.get('agent_status'),step=controller.get('step'),
            has_agent=(dest/'agent.jsonl').exists(),has_controller=bool(controller),files=files,
            release_sha256=hashlib.sha256(release.read_bytes()).hexdigest() if release.exists() else None)
        index.append(row);attempts.append(row)
    main=[r for r in attempts if r['kind']=='current_directory']
    passed=[r for r in main if isinstance(r['score'],(int,float)) and r['score']>=1]
    selected=(passed or main)[-1] if main else None
    cohort.append(dict(job=job,benchmark=b,task=tid,queue=queue.get('rows',{}).get(str(job)),
        selected=selected['local'] if selected else None,retained_pass=bool(passed)))
save(A/'index.json',index);save(A/'cohort.json',cohort);save(A/'queue-state.json',queue);save(A/'status.json',read(N/'status.json'))
manifest=dict(captured_at=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),
    tasks=len(cohort),attempts=len(index),attempts_with_agent=sum(r['has_agent'] for r in index),
    copied_bytes=sum(f['bytes'] for r in index for f in r['files']),
    releases=dict(collections.Counter(r['release'] for r in index)),
    note='Live attempts are partial snapshots; selected retained passes come from several releases. No agent inputs modified.')
save(A/'manifest.json',manifest)
archive=Path(str(A)+'.tar.gz')
with tarfile.open(archive,'w:gz') as tar:tar.add(A,arcname=A.name)
print(json.dumps(dict(snapshot=str(A),archive=str(archive),archive_bytes=archive.stat().st_size,**manifest)))
