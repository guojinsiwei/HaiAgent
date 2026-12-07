"""Diagnostic replay only: original grader and HAR, alternate environment base URL.

Never writes official run artifacts, source inputs, budgets or agent context.
"""
from pathlib import Path
import copy,hashlib,json,time,sys
sys.path.append('/data/share/lizh639/opencua-baseline-516-20261026')
from repair1.grading_compat import install as install_grading_compat
install_grading_compat()
from webarena_verified import WebArenaVerified
from webarena_verified.types.config import WebArenaVerifiedConfig
P=Path('/data/share/lizh639');A=P/'yz-semantic-audit-20261030-103405'
read=lambda p:json.loads(p.read_text())
index={r['local']:r for r in read(A/'index.json')};cohort=read(A/'cohort.json');rows=[]
tasks={'244'}
for selected in cohort:
    if not selected['selected']:continue
    entry=index[selected['selected']]
    if entry['benchmark']!='webarena_verified' or entry['score']!=0:continue
    source=Path(entry['source']);agent_input=read(source/'agent-input.json')
    if 'shopping_admin' in agent_input.get('sites',[]) and 'budget' not in str(read(source/'result.json').get('agent_status','')).lower():
        tasks.add(entry['task'])
for selected in cohort:
    if selected['task'] not in tasks:continue
    entry=index[selected['selected']];source=Path(entry['source']);cfg=read(source/'grader-config.json')
    original=WebArenaVerified(config=WebArenaVerifiedConfig.model_validate(cfg))
    args=dict(task_id=int(entry['task']),agent_response=source/'agent_response.json',network_trace=source/'network.har')
    base=original.evaluate_task(**args).model_dump(mode='json')
    alternative=copy.deepcopy(cfg)
    env=alternative['environments']['__SHOPPING_ADMIN__']
    env['urls']=[url.rstrip('/')+'/admin' for url in env['urls']]
    changed=WebArenaVerified(config=WebArenaVerifiedConfig.model_validate(alternative)).evaluate_task(**args).model_dump(mode='json')
    data=dict(task=entry['task'],source=str(source),time=time.time(),diagnostic_only=True,model_calls=0,
        original_environment=cfg['environments'],diagnostic_environment=alternative['environments'],
        original_replay=base,diagnostic_replay=changed,compatibility_shim='same repair1.grading_compat as deployed launch.py',
        source_har_sha256=hashlib.sha256((source/'network.har').read_bytes()).hexdigest(),
        source_answer_sha256=hashlib.sha256((source/'agent_response.json').read_bytes()).hexdigest())
    rows.append(data)
    (A/'case-evidence/grading-diagnostic.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
    print(json.dumps(dict(task=entry['task'],original=base['score'],diagnostic=changed['score'],
        original_status=base['status'],diagnostic_status=changed['status'],official_results_unchanged=True)),flush=True)
