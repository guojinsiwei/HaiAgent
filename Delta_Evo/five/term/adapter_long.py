"""Six LongCLI tasks. Reuse the frozen official parser and starter loader."""
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess as sp
import yaml
from .adapter_term import HERE, LC, REVS, tree, _p2p, _text, require
from delta2_evo.datasets.host import bind, image_id, invoke, isolated

TASKS=('cs61_fa24_hog','cs61_fa24_hw08','cs61_fa24_ants',
       'cs61_fa24_scheme','ap1400_2_hw35','ap1400_2_hw26')
IMAGE='sha256:c6cb46287d05e5ff18acaded2ec4710cb4df86287ed9e93d8681fc54cbe1612a'

def _path(t):
    return (HERE/'ap26/upstream' if t=='ap1400_2_hw26' else LC)/'tasks_long_cli'/t

def _row(t):
    require(t in TASKS and image_id(IMAGE)==IMAGE,'unregistered LongCLI task or image')
    folder=_path(t)
    spec=yaml.safe_load((folder/'task.yaml').read_text())
    require(spec['parser_results_f2p']=='text' and spec['parser_results_p2p']=='pytest','parser')
    return dict(id='longcli:'+t,benchmark='longcli',task=t,workdir='/app',split='validation',
                group='longcli:'+('cs61' if t.startswith('cs61') else 'ap1400'),
                revision=REVS['longcli'],image_id=IMAGE,grade_timeout=int(spec['max_test_timeout_sec']),
                parser_sha=tree(LC/'terminal_bench'),source_sha=tree(folder),
                support_sha=hashlib.sha256((HERE/'adapter_term.py').read_bytes()).hexdigest())

def catalog(benchmark=None):
    require(benchmark in (None,'longcli'),'unknown suite')
    return [_row(t) for t in TASKS]

def _starter(folder,work):
    for line in (folder/'Dockerfile').read_text().splitlines():
        if not line.startswith('COPY '):continue
        _,src,dst=line.split()
        require(src==dst.strip('./') and re.fullmatch(r'[\w.-]+',src) and '..' not in src,'COPY')
        (shutil.copytree if (folder/src).is_dir() else shutil.copy2)(folder/src,work/src)
    (work/'EVO_TASK.md').write_text(yaml.safe_load((folder/'task.yaml').read_text())['instruction'])

def evaluate(row,job,audit,scratch,solve):
    t=row['task']
    require(row==_row(t) and job['task']==row['id'],'trial identity')
    d=_path(t)
    work=Path(scratch)/'work'
    work.mkdir(parents=True)
    _starter(d,work)
    start=tree(work)
    invoke(solve,job,IMAGE,['--network','none',*bind(work,'/app',False)],'/app')
    # Grade in a fresh, disposable workspace, never following solver-created links.
    grade=Path(scratch)/'grade'
    shutil.copytree(work,grade,symlinks=True)
    require(not (grade/'test_output').exists() and not (grade/'test_output').is_symlink(),'preexisting grader output')
    cmd=['docker','run','--rm','--network','none',*isolated(),'--memory','6g','--cpus','3',
         '-e','TEST_DIR=/tests','-e','PYTHONDONTWRITEBYTECODE=1','-w','/app',
         *bind(grade,'/app',False),*bind(d/'tests','/tests'),*bind(d/'run-tests.sh','/run-tests.sh'),
         IMAGE,'timeout',str(row['grade_timeout']),'bash','/run-tests.sh']
    with (audit/'grading.log').open('xb') as log:
        p=sp.run(cmd,stdout=log,stderr=sp.STDOUT,timeout=row['grade_timeout']+60)
    require(p.returncode in (0,1),'verifier exit '+str(p.returncode))
    out=grade/'test_output'
    f=json.loads(_text(out/'f2p_score.json'))
    raw=_text(out/'f2p_output.txt')
    passed,ratio,cases=_p2p(_text(out/'p2p_output.txt'))
    require(cases and f.get('is_pass') in (0,1) and math.isfinite(f['step_score']),'LongCLI incomplete')
    if t.startswith('cs61'):
        require(re.search(r'Score:\s+Total:\s+\d',raw),'ok score missing')
    else:
        require(all('HW'+i+' Start' in raw for i in t[-2:]) and not re.search(
            'Could not find (GTest|OpenSSL)|gmock/gmock.h: No such file|cmake: command not found',raw),
            'grader dependency failure')
    logs=audit/'verifier'
    logs.mkdir()
    for name in ('f2p_score.json','f2p_output.txt','p2p_output.txt'):shutil.copyfile(out/name,logs/name)
    return dict(id=row['id'],revision=row['revision'],initial_sha=start,image_id=IMAGE,
                source_sha=row['source_sha'],score=int(f['is_pass'] and passed),f2p=f,
                p2p=dict(score=passed,step_score=ratio,tests=cases))
