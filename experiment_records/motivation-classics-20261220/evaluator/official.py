"""Invoke Harbor's own verifier in a fresh offline container. No grading assets enter solve."""
from pathlib import Path
import hashlib,json,subprocess as sp,time,uuid
from env_swe import ROOT, FLAGS, CLEAN, BASH, LIMIT, docker

BASE = ROOT.parent
HERE = ROOT/'evaluator'
PARSER = BASE/'swev-delta-r52-20261215/parser'
POOLS = (BASE/'swev-fourway-25-1207-data/selected',BASE/'tb2-pairfill-1208/sweplus10/original',HERE/'harbor')
# Same frozen Harbor invocation as the archived SWE-Verified campaigns.
# Verifier stdout remains private to the container. Only numerical aggregates
# leave the verifier. Do not expose task grading criteria to the solver.
SCRIPT = """set -eu
cd /testbed
test "$(git rev-parse HEAD)" = "$1"
mkdir -p /logs/verifier
cat >/tmp/submitted.patch
if test -s /tmp/submitted.patch; then
  git apply --binary /tmp/submitted.patch >/tmp/apply.log 2>&1 || exit 71
fi
export PIP_RETRIES=0 PIP_NO_INDEX=1 PIP_FIND_LINKS=/opt/offline-wheels HF_HUB_OFFLINE=1
export OFFICIAL_PARSER_PYTHON=/opt/paired-parser/python/bin/python3
export OFFLINE_SWE_REPO="$3"
hook=/opt/paired-parser/env.sh
case "$3" in pydata/xarray|pylint-dev/pylint) hook=/opt/offline_uv.sh;; esac
rc=0
BASH_ENV="$hook" /bin/bash /tests/test.sh >/tmp/verifier-run.log 2>&1 || rc=$?
/opt/paired-parser/python/bin/python3 -I /opt/score_summary.py "$2" "$rc"
"""

def bind(path,dest):
    return ['--mount','type=bind,source='+str(path.resolve(strict=True))+',target='+dest+',readonly']

def material(item):
    for d in POOLS:
        p=d/item['task']
        if (p/'tests').is_dir() and not (p/'tests').is_symlink():
            # Only authenticate the public issue statement here.
            ref=p/'instruction.md'
            if ref.is_file() and ref.read_text()!=item['goal'].replace('\r\n','\n').replace('\r','\n'):
                continue
            return p/'tests'
    return None

def assess(item,patch,directory):
    directory.mkdir(parents=True,exist_ok=True)
    runid=uuid.uuid4().hex
    name='mot-cl-eval-'+runid
    start=time.monotonic()
    data=dict(task=item['task'],image_id=item['image_id'],commit=item['commit'],
              patch_sha256=hashlib.sha256(patch.encode()).hexdigest(),grade_id=runid,
              status='ungraded',score=None)
    def finish(**result):
        data.update(result,elapsed_seconds=round(time.monotonic()-start,3))
        path=directory/('evaluation-'+runid+'.json')
        with path.open('x') as out:json.dump(data,out,indent=2)
        return data
    try:
        tests=material(item)
        if tests is None:return finish(reason='missing_registered_harbor_verifier')
        if len(patch.encode())>LIMIT:return finish(reason='submission_too_large')
        if not (PARSER/'python/bin/python3').is_file():return finish(reason='missing_frozen_parser')
        data['verifier']='Harbor SWE-bench Verified; swebench 4.0.3'
        wheelhouse=HERE/'wheels'
        lock=(wheelhouse/'lock.json').read_bytes()
        spec=json.loads(lock)
        if set(spec)!={p.name for p in wheelhouse.glob('*.whl')} or any(
            hashlib.sha256((wheelhouse/f).read_bytes()).hexdigest()!=sha for f,sha in spec.items()
        ):return finish(reason='offline_dependency_drift')
        data['wheel_lock']=hashlib.sha256(lock).hexdigest()
        extra=[]
        if item['repo'] in ('pydata/xarray','pylint-dev/pylint'):
            deps=HERE/'dependency-cache'
            data['public_metadata_lock']=hashlib.sha256((deps/'lock.json').read_bytes()).hexdigest()
            extra=bind(deps,'/opt/dependency-cache')
        cmd=['run','-i',*FLAGS,'--name',name,'--label','motivation.classic.grade='+runid,
             '--tmpfs','/logs:rw,nosuid,nodev,size=192m','--cap-add','DAC_OVERRIDE',
             *bind(tests,'/tests'),*bind(PARSER,'/opt/paired-parser'),*bind(wheelhouse,'/opt/offline-wheels'),
             *extra,*bind(HERE/'summary.py','/opt/score_summary.py'),
             *bind(HERE/'offline_uv.sh','/opt/offline_uv.sh'),*bind(HERE/'offline_resource.py','/opt/offline_resource.py'),
             '--entrypoint',CLEAN[0],item['image_id'],*CLEAN[1:],*BASH,SCRIPT,'grade',item['commit'],item['task'],item['repo']]
        p=docker(cmd,check=False,timeout=3000,input=patch.encode())
        if p.returncode==71:return finish(reason='model_patch_apply_failed')
        if p.returncode!=0:return finish(reason='grader_container_failed',exit=p.returncode)
        result=json.loads(p.stdout)
        if result.get('status')=='graded':
            if type(result['score']) is not int or result['score'] not in [0,1]:raise ValueError('invalid reward')
            if not result.get('tests',{}).get('FAIL_TO_PASS'):raise ValueError('missing test counts')
        elif result.get('status')!='ungraded' or result.get('score') is not None:raise ValueError('invalid report')
        return finish(**result)
    except sp.TimeoutExpired:
        docker(['stop','-t','4',name],timeout=35,check=False)
        return finish(reason='grader_timeout')
    except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:
        return finish(reason='verifier_error:'+type(exc).__name__)

