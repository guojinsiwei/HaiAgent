"""Freeze a proportionally stratified subset of the existing 80-task cohorts."""
import collections, hashlib, json, shutil
from pathlib import Path

ROOT=Path(__file__).resolve().parent
SEED='suz-semantic-3x50-20261027-v1'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')

def main():
    source=ROOT.parent/'SUZ-semantic-five-role'
    assert not (ROOT/'SUZ').exists(),'Preserve the frozen release'
    shutil.copytree(source,ROOT/'SUZ',ignore=shutil.ignore_patterns('runs','.test-tmp','__pycache__','*.pyc','.venv','.git'))
    files={p.relative_to(ROOT/'SUZ').as_posix():sha(p) for p in sorted((ROOT/'SUZ').rglob('*')) if p.is_file()}
    save(ROOT/'source-lock.json',dict(version='0.3.0',source=str(source),files=files))
    parent=ROOT.parent/'gui-methods-3x80-20261026'/'cohorts'
    selection={};jobs=[]
    for bench in ['osworld','webarena_verified','androidworld']:
        base=parent/bench;manifest=json.loads((base/'manifest.json').read_text(encoding='utf-8'))
        assert len(manifest['tasks'])==80
        groups=collections.defaultdict(list)
        for row in manifest['tasks']:groups[row['stratum']].append(row)
        quotas={k:len(v)*50//80 for k,v in groups.items()}
        remaining=50-sum(quotas.values())
        order=sorted(groups,key=lambda k:(-(len(groups[k])*50%80),hashlib.sha256((SEED+bench+k).encode()).hexdigest()))
        for k in order[:remaining]:quotas[k]+=1
        picked=[]
        for k in sorted(groups):
            rows=sorted(groups[k],key=lambda row:hashlib.sha256((SEED+bench+row['id']).encode()).hexdigest())
            picked.extend(rows[:quotas[k]])
        assert len(picked)==50
        dst=ROOT/'cohorts'/bench
        for row in picked:
            p=base/row['path'];assert sha(p)==row['sha256']
            target=dst/row['path'];target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
            jobs.append(dict(benchmark=bench,task=row['id'],path=row['path'],budget_bucket=bench+'/suz/'+row['id']))
        save(dst/'manifest.json',dict(seed=SEED,selection='Proportional largest remainder, deterministic SHA256 within strata; no outcomes read',parent_count=80,parent_manifest_sha256=sha(base/'manifest.json'),quotas=quotas,tasks=picked))
        selection[bench]=dict(count=50,manifest_sha256=sha(dst/'manifest.json'),parent_manifest_sha256=sha(base/'manifest.json'))
    save(ROOT/'selection-lock.json',dict(seed=SEED,benchmarks=selection))
    save(ROOT/'jobs.json',jobs)
    cfg=json.loads((ROOT.parent/'suz-multibench-20261026/model-config.json').read_text(encoding='utf-8'))
    cfg.update(mode='suz',output_recovery_reasoning_effort='low')
    save(ROOT/'model-config.json',cfg)
    save(ROOT/'experiment.json',dict(authorized=True,authorization='User requested highest-priority deployment, 50 tasks per benchmark, 2026-10-27',method='suz-semantic-five-role',tasks_per_benchmark=50,total_tasks=150,total_budget_cny=1200,per_task_budget_cny=8,priority='highest',cpu_only=True,model='glm-5.3-flash'))
    print(json.dumps(dict(tasks=len(jobs),source_files=len(files),budget_cny=1200,benchmarks=selection),indent=2))

if __name__=='__main__':main()
