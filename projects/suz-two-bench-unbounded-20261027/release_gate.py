"""Immutable code, configuration and task selection check before each job."""
import hashlib,json
from pathlib import Path
R=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def verify():
    e=json.loads((R/'experiment.json').read_text())
    assert e['authorized'] and e['total_tasks']==150 and e['total_budget_cny']==1200 and e['per_task_budget_cny']==8
    for name,digest in json.loads((R/'source-lock.json').read_text())['files'].items():
        assert sha(R/'SUZ'/name)==digest,'Changed SUZ file: '+name
    for name,digest in json.loads((R/'release-lock.json').read_text())['files'].items():
        assert sha(R/name)==digest,'Changed deployment file: '+name
    for b,row in json.loads((R/'selection-lock.json').read_text())['benchmarks'].items():
        p=R/'cohorts'/b/'manifest.json';assert sha(p)==row['manifest_sha256']
        tasks=json.loads(p.read_text())['tasks'];assert len(tasks)==50 and len({t['id'] for t in tasks})==50
        for task in tasks:assert sha(p.parent/task['path'])==task['sha256']
    if e.get('evaluation_revision')==2:
        evaluation=json.loads((R/'evaluation-cohort-v2.json').read_text());jobs=json.loads((R/'jobs.json').read_text())
        assert len(jobs)==e['historical_job_count']==evaluation['historical_job_count']
        assert sum(len(rows) for rows in evaluation['selected_jobs'].values())==150
        for benchmark,indices in evaluation['selected_jobs'].items():
            assert len(indices)==len(set(indices))==50
            assert all(jobs[i]['benchmark']==benchmark for i in indices)
            assert len({jobs[i]['task'] for i in indices})==50
    return dict(passed=True,release_sha256=sha(R/'release-lock.json'),model_calls=0)
if __name__=='__main__':print(json.dumps(verify()))
