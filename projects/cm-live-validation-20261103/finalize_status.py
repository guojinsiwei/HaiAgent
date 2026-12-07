"""Bind final local status to verified source, tests, remote artifacts and settled cost."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import shutil
import subprocess

root=Path(__file__).resolve().parent
cm=root.parent/'yz-harness-evolution-v06-20261103'
read=lambda path:json.loads(path.read_bytes())
save=lambda path,value:path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
lock=json.loads(subprocess.check_output(['node',str(cm/'cli.mjs'),'lock'],text=True,encoding='utf-8'))
assert lock==read(root/'source-lock-r5.json')
live=read(root/'live-status.json')
assert live['runtime_sha256']==lock['sha256'] and not live['worker_running']
assert live['settled_cny']==0.196626 and live['reserved_cny']==0
assert sum(row['requests'] for row in live['budget'])==3
assert read(root/'evidence-r3-verification.json')['files_verified']==521
assert read(root/'evidence-r5-verification.json')['files_verified']==618
job,=live['jobs']
coverage_path=root/'evidence-r5/background-work-r5/jobs'/job['id']/job['coverage']['path']
assert sha(coverage_path)==job['coverage']['sha256']
coverage=read(coverage_path)
assert coverage['reason_code']=='suite_does_not_expose_candidate_change'
assert len(coverage['cases'])==2
for row in coverage['cases']:
    assert row['status']=='no_semantic_difference'
    for arm in ('baseline','candidate'):
        assert row[arm]['experience_count']==row[arm]['handoff_count']==0
        ref=row[arm]['preflight']['request-equivalence.json']
        path=coverage_path.parent/ref['path']
        assert sha(path)==ref['sha256'] and read(path)['matched']

groups=[]
for name,count in [('node',253),('python',48),('regression',187),('bridge',3)]:
    filename=f'cm-r5-{name}-tests.log';path=cm/'artifacts'/filename
    log=path.read_text(encoding='utf-8-sig')
    if name=='node':
        assert f'tests {count}' in log and f'pass {count}' in log and 'fail 0' in log
    else:
        assert f'Ran {count} tests' in log and log.rstrip().endswith('OK')
    groups.append({'log':filename,'passed':count,'sha256':sha(path),'runtime_sha256':lock['sha256']})

previous=read(root/'source-lock-r4.json')
old_by_path={row['path']:row['sha256'] for row in previous['files']}
unchanged=['yz_source/src/controller.mjs','yz_source/src/collaboration-experience.mjs','yz_source/src/evaluation-rpc.mjs']
assert all(sha(cm/path)==old_by_path[path] for path in unchanged)
save(root/'coverage-r4-to-r5-binding.json',{'audit':'coverage-live-candidate-r4.json',
    'audit_sha256':sha(root/'coverage-live-candidate-r4.json'),'audit_runtime_sha256':previous['sha256'],
    'final_runtime_sha256':lock['sha256'],'unchanged_retrieval_sources':{path:sha(cm/path) for path in unchanged},
    'scope':'The 26-entry r4 audit uses the same retrieval/controller implementation; the r5 server independently validates the two actual suite cases.'})

registry=cm/'registry-cm-r5'
assert not registry.exists()
shutil.copytree(root/'evidence-r5/registry-r5',registry)
state=read(cm/'artifacts/STATUS.json')
save(cm/'artifacts/STATUS-before-r5.json',state)
state.update(recorded_at=datetime.now(timezone.utc).isoformat(),runtime_sha256=lock['sha256'],source_files=len(lock['files']))
state['validation']={'kind':'ordinary regression plus real candidate generation and deployed no-coverage rejection',
    'passed':sum(row['passed'] for row in groups),'failed':0,'groups':groups,
    'real_validation_status':'../../cm-live-validation-20261103/live-status.json',
    'report':'../../cm-live-validation-20261103/RESULT.txt'}
state['activation'].update(production_daemon_running=False,production_configured=True,
    registry_directory=str(registry),remote_runtime='runtime-r5',remote_registry='registry-r5',
    active_version=live['active_version'],active_experience_count=0,published_candidate_count=0,
    pending_setup=[],local_registry_status='verified copy of the source-pinned isolated study registry; candidate retained, no promotion')
state['boundaries'].update(positive_task_benefit_proven=False,task_level_evaluation_completed=False,
    task_interaction_authorized_for_this_study=True)
state['live_validation']={'status':'blocked_coverage; bounded study stopped',
    'settled_cny_at_last_read':0.196626,'reserved_cny_at_last_read':0,'real_requests_settled':3,
    'real_candidate_experiences':3,'first_actual_reflection':'protocol_rejected',
    'one_protocol_repair':'passed; candidate recorded',
    'strictly_equivalent_audit_entries':25,'strict_entries_with_exposure':0,
    'non_equivalent_entry_with_exposure':1,'deployed_worker_result':job['status'],
    'deployed_worker_reason':job['coverage']['reason_code'],'r5_paid_attempts':0,
    'gui_environment_preflight':'two isolated ready images byte-identical; official initial score 0',
    'full_gui_task_pair_executed':False,'formal_campaign_changed':False,
    'remaining_work_for_benefit_validation':'Obtain held-out real frozen role entries exposing the learned conditions, then run actual paired models and the independent task.'}
save(cm/'artifacts/STATUS.json',state)
save(cm/'artifacts/source-lock.json',lock)
save(root/'final-verification.json',{'runtime_sha256':lock['sha256'],'source_files':len(lock['files']),
    'ordinary_tests_passed':491,'archive_files_verified':1139,'deployed_suite_cases_verified':2,
    'real_requests':3,'settled_cny':0.196626,'reserved_cny':0,'published_candidates':0,'worker_running':False})
print(json.dumps(read(root/'final-verification.json')))
