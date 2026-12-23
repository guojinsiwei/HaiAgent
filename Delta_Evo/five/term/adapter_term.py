"""Paired LongCLI and Terminal-Bench 2.1. No test or verifier mount at solve time."""
import ast
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import tempfile
import tomllib
import yaml

from delta2_evo.datasets.host import bind, docker, image_id, invoke, isolated

HERE=Path(__file__).resolve().parent
LC=HERE/'long6/upstream'
TB=HERE/'tb21'
REVS={'longcli':'2015f37b5c458f2562354de6b415e9182c91af64',
      'tb21':'12b7565679ce5006230b820666353673a133db93'}
LONG=('cs61_fa24_hog','cs61_fa24_hw08','cs61_fa24_ants','cs61_fa24_cats','cs61_fa24_scheme','ap1400_2_hw35')
TERMS=('log-summary-date-ranges','cancel-async-tasks','regex-log','circuit-fibsqrt',
       'gcode-to-text','large-scale-text-editing')
LONG_IMG='sha256:9a76a14a86906c7441ebe1bd1c92c36fec3d1aace34aac49f40f1f7ac548d916'
TB_IDS=dict(zip(TERMS,(
    '748e8485201e72133a9400dc8f6f524eb20e9812655eef41b32a1cc21796bdef',
    '760c5426807dc80edd6a1b1c3675c197599fc3f9cb46b1a06e7539cb94818553',
    '0a15c19cc78685f8d322945e882ba702ef3d0265d1f621ee00991b8e64ddb750',
    '133688d2a04ad9fd39267badd3d61ac22c91c09162d682e44d4396b3445123ab',
    '174ac52b2c4ae7e2bad19ae1f5e61ee91b1344c8ab1bf57bed5333c15249a402',
    '4ca0b429596fd62b9fab0a787e276ee7ee3faf2761b56473232327218c462c56'),strict=True))

def require(ok,why):
    if not ok:raise ValueError(why)

def tree(path):
    return hashlib.sha256(json.dumps([
        (str(f.relative_to(path)),hashlib.sha256(f.read_bytes()).hexdigest())
        for f in sorted(path.rglob('*')) if f.is_file()],separators=(',',':')).encode()).hexdigest()

def _row(domain,t):
    info=dict(id=domain+':'+t,benchmark=domain,task=t,workdir='/app',split='validation',
              revision=REVS[domain])
    if domain=='longcli':
        require(t in LONG,'task outside LongCLI sample')
        d=LC/'tasks_long_cli'/t
        meta=yaml.safe_load((d/'task.yaml').read_text())
        require(meta['parser_results_f2p']=='text' and meta['parser_results_p2p']=='pytest','parser')
        img=LONG_IMG
        info.update(group='longcli:'+('cs61' if t.startswith('cs61') else 'ap1400'),
                    grade_timeout=int(meta['max_test_timeout_sec']),parser_sha=tree(LC/'terminal_bench'))
    else:
        require(domain=='tb21' and t in TERMS,'task outside TB2.1 sample')
        d=TB/t
        meta=tomllib.loads((d/'task.toml').read_text())
        index=tomllib.loads((TB/'dataset.toml').read_text())
        require(index['dataset']['name']=='terminal-bench/terminal-bench-2-1','dataset version')
        require(meta['task']['name']=='terminal-bench/'+t and
                meta['environment']['docker_image']=='alexgshaw/'+t+':20251031','TB2.1 image')
        ref,=[x for x in index['tasks'] if x['name']==meta['task']['name']]
        img='sha256:'+TB_IDS[t]
        info.update(group='tb21:'+meta['metadata']['category'],task_digest=ref['digest'],
                    grade_timeout=int(meta['verifier']['timeout_sec']),wheels_sha=tree(HERE/'wheelhouse/313'))
    require(image_id(img)==img,'image drift')
    return dict(info,image_id=img,source_sha=tree(d))

def catalog(benchmark=None):
    require(benchmark in (None,*REVS),'unknown suite')
    return [_row(domain,t) for domain,tasks in [('longcli',LONG),('tb21',TERMS)]
            if benchmark in (None,domain) for t in tasks]

def _prepare(row,work):
    t=row['task']
    if row['benchmark']=='longcli':
        d=LC/'tasks_long_cli'/t
        for line in (d/'Dockerfile').read_text().splitlines():
            if not line.startswith('COPY '):continue
            _,src,dst=line.split()
            require(src==dst.strip('./') and re.fullmatch(r'[\w.-]+',src) and '..' not in src,'COPY')
            (shutil.copytree if (d/src).is_dir() else shutil.copy2)(d/src,work/src)
        prompt=yaml.safe_load((d/'task.yaml').read_text())['instruction']
    else:
        d=TB/t
        docker('run','--rm','--network','none',*isolated(),*bind(work,'/out',False),
               row['image_id'],'bash','-ec','cp -R /app/. /out/')
        prompt=(d/'instruction.md').read_text()
    with (work/'EVO_TASK.md').open('x') as f:f.write(prompt)
    return d

def _p2p(text):
    # Use the exact upstream parser without loading the unrelated agent and API stack.
    ns={'logger':logging.getLogger('longcli')}
    for name in ('base_parser.py','pytest_parser.py'):
        path=LC/'terminal_bench/parsers'/name
        mod=ast.parse(path.read_text())
        mod.body=[n for n in mod.body if not (isinstance(n,ast.ImportFrom)
                  and (n.module or '').startswith('terminal_bench'))]
        exec(compile(mod,str(path),'exec'),ns)
    path=LC/'terminal_bench/harness/harness.py'
    mod=ast.parse(path.read_text())
    functions=[next(n for n in ast.walk(mod) if isinstance(n,ast.FunctionDef) and n.name==f)
               for f in ('_round_sig','_compute_pytest_metrics_from_content')]
    exec(compile(ast.Module(body=functions,type_ignores=[]),str(path),'exec'),ns)
    return ns['_compute_pytest_metrics_from_content'](text)

def _text(p):
    require(p.is_file() and p.resolve()==p.absolute() and p.stat().st_size<32*2**20,'bad output '+p.name)
    return p.read_text(errors='replace')

def _grade(row,d,work,logs):
    args=['docker','run','--rm','--network','none',*isolated(),'--memory','6g','--cpus','3',
          '-e','TEST_DIR=/tests','-e','PYTHONDONTWRITEBYTECODE=1','-w','/app',
          *bind(work,'/app',False),*bind(d/'tests','/tests')]
    long=row['benchmark']=='longcli'
    if long:
        args+=bind(d/'run-tests.sh','/run-tests.sh')
        script='exec bash /run-tests.sh'
    else:
        args+=bind(logs,'/logs/verifier',False)+bind(HERE/'wheelhouse/313','/wheels')+bind(HERE/'uvbin','/opt/uv')
        if row['task']=='regex-log':
            args+=bind(HERE/'py313','/usr/local')+['-e','LD_LIBRARY_PATH=/usr/local/lib:/usr/local/aux']
        # Replace only the online fetch of uv and its dependencies. Keep official
        # workspace preparation, uvx command, pytest, test scripts and reward verbatim.
        src=(d/'tests/test.sh').read_text()
        prefix,marker,body=src.partition('source $HOME/.local/bin/env')
        require(marker and 'https://astral.sh/uv/0.9.5/install.sh' in prefix and
                'pytest-json-ctrf==0.3.5' in body and 'pytest==8.4.1' in body,'unknown TB verifier')
        script='export PATH=/opt/uv:$PATH UV_OFFLINE=1 UV_NO_INDEX=1 UV_FIND_LINKS=/wheels UV_PYTHON_DOWNLOADS=never\n'+body
    cmd=[*args,row['image_id'],'timeout',str(row['grade_timeout']),'bash','-c',script]
    with (logs.parent/'grading.log').open('xb') as log:
        p=sp.run(cmd,stdout=log,stderr=sp.STDOUT,timeout=row['grade_timeout']+60)
    require(p.returncode in (0,1),'verifier exit '+str(p.returncode))
    if long:
        out=work/'test_output'
        f=json.loads(_text(out/'f2p_score.json'))
        raw=_text(out/'f2p_output.txt')
        p2p=_text(out/'p2p_output.txt')
        passed,ratio,cases=_p2p(p2p)
        require(cases and f.get('is_pass') in (0,1) and math.isfinite(f['step_score']) and raw.strip(),'LongCLI incomplete')
        if row['task'].startswith('cs61'):
            require(re.search(r'Score:\s+Total:\s+\d',raw),'ok score missing')
        else:
            require('HW3 Start' in raw and 'HW5 Start' in raw and 'CMake Error' not in raw,'CMake failure')
        for name in ('f2p_score.json','f2p_output.txt','p2p_output.txt'):shutil.copyfile(out/name,logs/name)
        return dict(score=int(f['is_pass'] and passed),f2p=f,p2p=dict(score=passed,step_score=ratio,tests=cases))
    summary=json.loads(_text(logs/'ctrf.json'))['results']['summary']
    reward=_text(logs/'reward.txt').strip()
    require(reward in ('0','1') and summary['tests']>0 and summary['passed']+summary['failed']>0
            and int(reward)==int(summary['failed']==0),'TB verifier missing or inconsistent')
    return dict(score=int(reward),tests=summary)

def evaluate(row,job,audit,scratch,solve):
    require(row==_row(row['benchmark'],row['task']) and job['task']==row['id'],'trial identity')
    scratch=Path(scratch)
    work=scratch/'work'
    work.mkdir(parents=True)
    d=_prepare(row,work)
    start=tree(work)
    invoke(solve,job,row['image_id'],['--network','none',*bind(work,'/app',False)],row['workdir'])
    # Reject links on untrusted solver output. Never read through them on the host.
    require(not any(f.is_symlink() or not (f.is_file() or f.is_dir()) for f in work.rglob('*')),'workspace links')
    logs=Path(audit)/'verifier'
    logs.mkdir()
    checkout=scratch/'grade'
    shutil.copytree(work,checkout)
    require(not (checkout/'test_output').exists(),'existing grading files')
    result=_grade(row,d,checkout,logs)
    return dict(result,id=row['id'],revision=row['revision'],initial_sha=start,image_id=row['image_id'],
                source_sha=row['source_sha'])
