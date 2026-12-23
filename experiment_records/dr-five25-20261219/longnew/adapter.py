"""Frozen AP1400 and xv6 tasks, official graders in separate offline containers."""
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import yaml
from delta2_evo.datasets.host import bind, image_id, invoke, isolated
from term.adapter_long import IMAGE, _starter
from term.adapter_term import LC, REVS, _p2p, _text, require, tree


HERE = Path(__file__).resolve().parent
TASKS = ('ap1400_2_hw26', '61810_util', '61810_thread', '61810_cow', '61810_pgtbl')
PROTECTED = {'ap1400_2_hw26':4, '61810_util':72, '61810_thread':71,
             '61810_cow':70, '61810_pgtbl':63, '61810_syscall':65}


def _sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def _row(t):
    require(t in TASKS,'unregistered task')
    folder = HERE/'tasks'/t
    spec = yaml.safe_load((folder/'task.yaml').read_text())
    require(spec['parser_results_f2p']=='text' and spec['parser_results_p2p']=='pytest','parser')
    xv = t.startswith('61810_')
    img = (HERE/'xv6-image.id').read_text().strip() if xv else IMAGE
    require(image_id(img)==img,'image mismatch')
    return dict(id='longcli:'+t,benchmark='longcli',task=t,workdir='/app',split='validation',
                group='longcli:'+('61810' if xv else 'ap1400'),revision=REVS['longcli'],
                image_id=img,grade_timeout=int(spec['max_test_timeout_sec']),
                parser_sha=tree(LC/'terminal_bench'),source_sha=tree(folder),
                support_sha=_sha(Path(__file__)))


def catalog(benchmark=None):
    require(benchmark in (None,'longcli'),'unknown suite')
    return [_row(t) for t in TASKS]


def evaluate(row,job,audit,scratch,solve):
    task = row['task']
    require(row==_row(task) and job['task']==row['id'] and job['benchmark']=='longcli','identity drift')
    folder = HERE/'tasks'/task
    work,grade = Path(scratch)/'work',Path(scratch)/'grade'
    work.mkdir(parents=True)
    _starter(folder,work)
    start = tree(work)
    audit = Path(audit)
    audit.mkdir(exist_ok=True,parents=True)
    img = row['image_id']
    invoke(solve,job,img,['--network','none',*bind(work,'/app',False)],'/app')
    require(not any(f.is_symlink() or not(f.is_file() or f.is_dir()) for f in work.rglob('*')),
            'unsafe workspace links')
    shutil.copytree(work,grade,symlinks=True)
    require(not (grade/'test_output').exists(),'preexisting grader output')
    cmd = ['docker','run','--pull','never','--rm','--network','none',*isolated(),'--memory','6g',
           '--cpus','3','-e','TEST_DIR=/tests','-e','PYTHONDONTWRITEBYTECODE=1','-w','/app',
           *bind(grade,'/app',False),*bind(folder/'tests','/tests'),*bind(folder/'run-tests.sh','/run-tests.sh'),
           img,'timeout',str(row['grade_timeout']),'bash','/run-tests.sh']
    with (audit/'grading.log').open('xb') as log:
        p = subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=row['grade_timeout']+60)
    require(p.returncode in (0,1),'verifier exit '+str(p.returncode))
    out = grade/'test_output'
    logs = audit/'verifier'
    logs.mkdir()
    for name in ('f2p_score.json','f2p_output.txt','p2p_output.txt'):
        _text(out/name)
        shutil.copyfile(out/name,logs/name)
    f = json.loads(_text(logs/'f2p_score.json'))
    raw = _text(logs/'f2p_output.txt')
    passed,ratio,cases = _p2p(_text(logs/'p2p_output.txt'))
    require(cases and f.get('is_pass') in (0,1) and math.isfinite(f['step_score']),'incomplete grade')
    if task.startswith('61810_'):
        errors = (r"(?:qemu-system-riscv64|riscv64-linux-gnu-\w+|bc|python3): (?:command )?not found|"
                  r"error while loading shared libraries|/dev/null: Permission denied|"
                  r"Couldn't find a riscv64 version|unexpectedly closed the monitor")
        require(not re.search(errors,raw+'\n'+_text(audit/'grading.log'),re.I),'xv6 toolchain failure')
        require(re.search(r'Score:\s*\d+\s*/\s*\d+',raw) or
                re.search(r'(?:[\w/.-]+\.[cSh]:\d+:\d+: (?:fatal )?error:|undefined reference to)',raw),
                'xv6 missing grading evidence')
    else:
        require(all('HW'+i+' Start' in raw for i in task[-2:]) and not re.search(
            'Could not find (GTest|OpenSSL)|gmock/gmock.h: No such file|cmake: command not found',raw),
            'AP grader dependency failure')
    return dict(id=row['id'],revision=row['revision'],initial_sha=start,image_id=img,
                source_sha=row['source_sha'],score=int(f['is_pass'] and passed),f2p=f,
                p2p=dict(score=passed,step_score=ratio,tests=cases))
