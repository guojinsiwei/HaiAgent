"""Reproduce the grader collision for the failed R11 job without making predictions.

Only the two new-file hunks are replayed in an empty temporary directory.
No code, model, grader tests, or benchmark jobs are executed. Never write a score.
"""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

from engine import ROOT, check, read, digest, launch, make
from design10 import locked
from delta2_evo.datasets import host
from delta2_evo.datasets.grading import output_issues

JOB = '3e5de1505d50b01a0687'
TASK = 'getmoto__moto-5177'
FILE = 'tests/test_kms/test_kms_grants.py'
PATCH = '06c8c7930ed75cba5ada412689d858cf161461d1a6b52c9bb495a8b0d5fbbc1c'
TEST = '463173614c14385e485f27dadf9e6d98152b52341926d131024793a2978d086b'
EVAL = 'fe956c024324604a59115797a0ee2b5a4645b1c157e3b0e1478cc945f1e6832a'
LOG = 'be4b1ce2c6798e70409f6f517dd4be16462afe7750836dacb46b669bcff2bdf9'
RUN = 'evo-f9830b5e1452ad5c5bfc'
CONFLICT = 'error: '+FILE+': already exists in working directory'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify():
    import pyarrow.parquet as pq
    from swebench.harness import run_evaluation as grading
    check(Path.cwd()==ROOT and ROOT.name=='delta-evo-r11-20261217' and
          digest(read('campaign.json'))=='47a91d609d850b0f12e01d6f4989daed4963c878f0a512d3650d0989bb17f716','scope')
    d=ROOT/'runs'/JOB
    c=read(d/'assignment.json')
    check(digest(c)=='b4073b6d23e528afc224c94ab36110035f91db361e7bead12d0604fa8c83900f' and
          c['label']=='r11' and c['row']['task']==TASK and c in read('validation-cases.json'),'case')
    a,s=d/'parent/audit',d/'parent/scratch'
    z=read(d/'outcome.json')
    job=read(d/'parent/job.json')
    check(job==make(c['row'],'parent',c['experiment'],c['policy']) and z['job']==JOB and
          z['status']=='error' and z['reason']=='RuntimeError' and z['official_present'] is False
          and not (a/'official.json').exists() and not (s/'report.json').exists(),'unexpected completion')
    pin,wire=read(a/'pair-identity.json'),read(a/'pair-transport.json')
    check(all(pin[k]==job[k] for k in ('task','experiment','arm','source','policyId')) and
          all(wire[k]==job[k] for k in ('task','experiment','arm')) and wire['ok'] and
          not wire['unsettled'] and wire['requests']==166,'transport')
    root=Path(grading.__file__).resolve().parents[2]
    check(subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()==host.FORK
          and not subprocess.check_output(['git','diff','HEAD','--','swebench'],cwd=root),'grader drift')
    parquet=launch.META['gym_parquet']
    check(sha(parquet.read_bytes())==host.SWE_SHA,'training split drift')
    cols='instance_id repo base_commit problem_statement version test_patch hints_text PASS_TO_PASS FAIL_TO_PASS'.split()
    row,=pq.read_table(parquet,filters=[('instance_id','=',TASK)],columns=cols).to_pylist()
    spec=grading.make_test_spec(row)
    test=row['test_patch'].encode()
    grade=read(s/'grader.json')
    folder=Path(grading.RUN_EVALUATION_LOG_DIR)/RUN/'delta2-evo'/TASK
    patch=(s/'model.patch').read_bytes()
    log=(folder/'test_output.txt').read_bytes()
    check(grade['run']==RUN and grade['task']==TASK and not grade['diagnostic'] and not grade['verified'] and
          not read(s/'unverified-report.json')[TASK]['patch_successfully_applied'] and
          set(grade['issues'])=={'test_patch_conflict','official_patch_not_applied'},'unexpected grading status')
    check(sha(test)==TEST and sha(spec.eval_script.encode())==EVAL and
          (folder/'eval.sh').read_bytes()==spec.eval_script.encode() and test in spec.eval_script.encode() and
          sha(patch)==PATCH and patch==(folder/'patch.diff').read_bytes() and sha(log)==LOG,'asset changed')
    check(output_issues(log.decode(errors='replace'))==['test_patch_conflict'] and
          CONFLICT.encode() in log and len(spec.FAIL_TO_PASS)==7,'unrecognized collision')
    # Use only the original patches. No test is executed. No existing git worktree is modified.
    with tempfile.TemporaryDirectory(prefix='r11-5177-') as tmp:
        def apply(data,check_only):
            args=['git','apply','--include='+FILE]
            if check_only:args.append('--check')
            return subprocess.run(args,cwd=tmp,input=data,capture_output=True,timeout=20,
                                  env={'PATH':os.environ['PATH'],'LC_ALL':'C','GIT_CONFIG_NOSYSTEM':'1',
                                       'GIT_CONFIG_GLOBAL':os.devnull})
        check(apply(test,True).returncode==0 and apply(patch,False).returncode==0,'pristine check')
        path=Path(tmp)/FILE
        check(path.is_file() and path.resolve()==path and path.read_bytes()==(s/'work'/FILE).read_bytes(),
              'prediction mismatch')
        conflict=apply(test,True)
        check(conflict.returncode!=0 and CONFLICT.encode() in conflict.stderr,'conflict not reproduced')
    return dict(scope='diagnostic_only',job=JOB,assignment=digest(c),task=job['task'],label=c['label'],
                origin=RUN,evaluator=host.FORK,model_patch_sha256=PATCH,test_patch_sha256=TEST,
                eval_sha256=EVAL,log_sha256=LOG,original_issues=grade['issues'],expected_fail_to_pass=7,
                pristine_file_check=True,conflict_reproduced=True,conflict='both create the same new test path',
                added_requests=0,official_score_available=False,requires_fresh_attempt=True)


if __name__=='__main__':
    os.umask(0o077)
    z=locked('grade5177-diagnostic.json',verify())
    print(z['scope'],z['job'],'conflict',z['conflict_reproduced'],'score',z['official_score_available'])
