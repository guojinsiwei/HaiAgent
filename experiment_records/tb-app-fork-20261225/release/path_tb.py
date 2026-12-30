import importlib.util
from infra_tb import ROOT,read,save,sha
from fork_gate import require
from delta2_evo.datasets.host import bind
from delta2_evo.datasets.host import invoke
from functools import lru_cache

@lru_cache
def adapter(i):
    name,checksum=[
        ('dr-five25-20261219','7619078ecd50daff4ca11d333af80d9b1335bc329c609be24d40aa400cf07c91'),
        ('dv5-pair25-20261219','af34565bffa593998b6feebc7f9ab6dba9df32e698a2b9ce83f4a10d8f16dd69')
    ][i]
    p=ROOT.parent/name/'tbnew/adapter.py'
    require(sha(p.read_bytes())==checksum,'TB adapter drift')
    spec=importlib.util.spec_from_file_location('tb_suite_'+str(i),p)
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def resolve(point):
    t=point['task']
    m=adapter(1)
    row=m._row('tb21',t)
    require(row in read(m.HERE/'rows.json') and row['image_id']==point['image'] and
            row['source_sha']==point['source_sha'] and row['revision']==point['source']['revision'],'environment drift '+t)
    return m,row


def run(point,job,d,solve,offline):
    m,row=resolve(point)
    work=d/'scratch/work'
    work.mkdir(parents=True)
    m._tb._prepare(row,work)
    require(m._tb.tree(work)==point['initial_sha'] and (work/'EVO_TASK.md').read_text()==point['instruction'],'path workspace')
    save(d/'audit/restored.json',dict(point=point['id'],public_state=m._tb.tree(work)))
    invoke(solve,job,row['image_id'],['--network','none',*bind(work,'/app',False)],'/app')
    require(not offline or m._tb.tree(work)==point['initial_sha'],'offline mutation')
    return grade(d,point)
def grade(d,point):
    import shutil
    m,row=resolve(point)
    work=d/'scratch/work'
    require(read(d/'solved.json')['point']==point['id'] and not (d/'audit/official.json').exists(),'grading identity')
    require(not any(f.is_symlink() or not (f.is_file() or f.is_dir()) for f in work.rglob('*')),'workspace links')
    checkout=d/'scratch/grade'
    logs=d/'audit/verifier'
    logs.mkdir()
    shutil.copytree(work,checkout)
    require(not (checkout/'test_output').exists(),'pre-existing output')
    result=m._tb._grade(row,m._tb.TB/point['task'],checkout,logs)
    save(d/'audit/official.json',dict(result,id=row['id'],revision=row['revision'],initial_sha=point['initial_sha'],
        image_id=row['image_id'],source_sha=row['source_sha']))
    return result['score']
