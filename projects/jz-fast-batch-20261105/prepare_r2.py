"""Build a frozen second revision without rewriting original traces or registry."""
from pathlib import Path
import json,subprocess,tarfile,hashlib
R=Path(__file__).resolve().parent;JZ=R.parent/'JZ'
source=(R/'run_batch.py').read_text()
source=source.replace("R/'runtime", "R/'runtime-r2").replace("R/'registry'", "R/'registry-r2'")
source=source.replace("R/'source-lock.json'", "R/'source-lock-r2.json'")
source=source.replace("assert previous['status']=='stopped' and not (R/'batch-learning').exists(),'Only stopped training phase may resume'",
    "assert previous['status']=='stopped' and len(previous['results'])==8 and not (R/'batch-learning-r2').exists(),'Only completed eight-task batch may restart learning'")
source=source.replace("save(R/'live-status.json',state)","save(R/'live-status-r2.json',state)")
source=source.replace("lock['sha256'],baseline['config'])", "json.loads((R/'source-lock.json').read_bytes())['sha256'],baseline['config'])")
for old,new in [('model-config.json','model-config-r2.json'),('batch-learning\'','batch-learning-r2\''),
    ('learning-meter','learning-meter-r2'),('resume-sources.json','reused-sources-r2.json'),
    ('validation-source-','validation-source-r2-'),('suite.json','suite-r2.json'),('background.json','background-r2.json'),
    ("R/'evaluation'","R/'evaluation-r2'"),('evaluate_batch.mjs','evaluate_batch_r2.mjs'),
    ('evaluation-result.json','evaluation-result-r2.json'),('inheritance.json','inheritance-r2.json'),
    ("'inheritance',active","'inheritance-r2',active"),('local-coverage.json','local-coverage-r2.json')]:
    source=source.replace(old,new)
# Eight original task directories are required; never silently recollect a missing training task.
source=source.replace("sources=[];reused={}","sources=[];reused={}\n        assert all((R/('train-'+str(i))/'batch-source.json').is_file() for i in range(1,9))")
source=source.replace('--resume-training','--resume-learning')
source=source.replace('from batch_recovery import review_closed_reservations,validate_resume_source',
    'from batch_recovery import review_closed_reservations,validate_resume_source\nfrom evaluation_plan import build_evaluation_plan,inspect_native_coverage')
source=source.replace("candidate=result['candidate'];validation=", """candidate=result['candidate']
        registry_state=cli('status','--registry',str(R/'registry-r2'))
        plan=build_evaluation_plan(registry_state['versions'][candidate['parent']],candidate)
        save(R/'evaluation-plan-r2.json',plan);state['candidate_changes']=plan
        if not plan['runtime_changed']:
            state['status']='finished_no_runtime_change';return
        validation=""")
source=source.replace("evaluation=json.loads((R/'evaluation-result-r2.json').read_bytes());state['evaluation']=evaluation", """evaluation=json.loads((R/'evaluation-result-r2.json').read_bytes());state['evaluation']=evaluation
        diagnostics=[]
        for coverage in (R/'evaluation-r2').rglob('coverage.json'):
            diagnostics.append(inspect_native_coverage(plan,coverage))
        save(R/'coverage-diagnostics-r2.json',diagnostics)""")
compile(source,'run_batch_r2.py','exec');(R/'run_batch_r2.py').write_text(source)
evaluator=(R/'evaluate_batch.mjs').read_text().replace('./runtime/','./runtime-r2/').replace('background.json','background-r2.json').replace('evaluation-result.json','evaluation-result-r2.json')
if not (R/'evaluate_batch_r2.mjs').exists():(R/'evaluate_batch_r2.mjs').write_text(evaluator)
test=(R/'verify_batch_entry.py').read_text().replace("P/'runtime'", "P/'runtime-r2'")
(R/'verify_batch_entry_r2.py').write_text(test)
lock=json.loads(subprocess.check_output(['node',str(JZ/'cli.mjs'),'lock'],text=True,encoding='utf-8'))
(R/'source-lock-r2.json').write_text(json.dumps(lock,indent=2)+'\n')
archive=R/'jz-runtime-r2.tar.gz'
with tarfile.open(archive,'w:gz') as tar:
    for row in lock['files']:tar.add(JZ/row['path'],arcname='runtime-r2/'+row['path'])
    for asset in (JZ/'yz_source').rglob('*'):
        if asset.is_file() and asset.suffix not in ('.py','.mjs','.pyc') and not any(x in ('__pycache__','artifacts','.test-tmp','node_modules') for x in asset.relative_to(JZ).parts):
            tar.add(asset,arcname='runtime-r2/'+asset.relative_to(JZ).as_posix())
    tar.add(JZ/'package.json',arcname='runtime-r2/package.json')
print(json.dumps({'source_sha256':lock['sha256'],'archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest()}))
