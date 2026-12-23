"""One authorized, fresh attempt per interrupted G1 job. Run inside R10."""
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import types

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import experiment10 as experiment
import run10 as runner
import engine
from engine import ROOT, check, digest, read, save
from design10 import hashfiles, locked
from feedback10 import summarize
import handoff10
import transport10
from relay10 import _route

TAG = 'g1-retry1'
EXPECTED = {
    '166e0720900659fa4ef3':'gpt_response_id_changed',
    'bcedee627e435a43541d':'gpt_response_id_changed',
    'ca1e1e2dbb35974215bf':'gpt_stream_transport_error',
    '93f804c27c4a9e48f10f':'gpt_http_403',
    'e63afe5f5bd1968197a3':'gpt_policy_refusal',
    '6d84b0e9d08a2003a922':'gpt_responses_error_event',
    '4dcb2da2e1b996dea750':'gpt_http_403',
    '42f796e93446b1f0d3a1':'gpt_http_403',
    '3c001137f8fb4f3eee84':'gpt_http_403',
    '9618100cb43cbd1f322c':'gpt_http_403',
}

def prepare(cfg, programs):
    original = read('g1-cases.json')
    check(original == experiment.cases(cfg,'g1',programs) and len(original)==20,'G1 manifest')
    retained, mapping, merged = {}, {}, []
    for c in original:
        key = c['job']
        d = ROOT/'runs'/key
        audit = d/'parent/audit'
        z = experiment.verify(c,read(d/'outcome.json'))
        old = engine.make(c['row'],'parent',c['experiment'],c['policy'])
        check(read(d/'parent/job.json')==old and d.resolve()==d,'old worker')
        if key not in EXPECTED:
            check(z['status']=='scored','unexpected missing score')
            retained[key] = digest(z)
            merged.append(c)
            continue
        check(z['status']=='error' and z['reason']==EXPECTED[key] and
              read(audit/'provider-stop.json')['reason']==z['reason'] and
              z['official_present'] is False and not (audit/'official.json').exists()
              and not (d/'parent/result.json').exists(),'scored or unexpected failure')
        exp = digest([TAG,c['experiment'],digest(z)])
        fresh = dict(c,experiment=exp,job=exp[:20])
        job = engine.make(c['row'],'parent',exp,c['policy'])
        check({k:v for k,v in old.items() if k not in ('id','experiment')} ==
              {k:v for k,v in job.items() if k not in ('id','experiment')},'settings drift')
        check(not any(job['prefix_'+k] for k in ('requests','tokens','spent','seconds')) and
              not os.path.lexists(ROOT/'runs'/fresh['job']),'nonempty retry')
        mapping[key] = dict(job=fresh['job'],task=job['task'],label=c['label'],reason=z['reason'],
                            original_receipts=hashfiles([d/'outcome.json',audit/'host-ledger.jsonl',
                                                        audit/'provider-events.jsonl']))
        merged.append(fresh)
    check(set(mapping)==set(EXPECTED) and len(retained)==10 and
          len({x['job'] for x in merged})==20,'wrong scope')
    return merged,dict(campaign=digest(cfg),original=digest(original),retained=retained,
                       attempts=mapping,manifest=digest(merged),
                       patch=hashfiles([ROOT/'ops'/p for p in ('recover10.py','transport10.py',
                                            'relay_alias10.mjs','test_recovery10.mjs')]))

def check_hold():
    hold=ROOT/'HOLD'
    check(hold.is_file() and not hold.is_symlink() and hold.samefile('feedback-armed.json')
          and read(hold)==handoff10.verify(),'not the original handoff marker')
    p=read('progress.json')
    check(p['phase']=='g1' and p['status']=='held' and not p['waiting'] and not p['active']
          and p['finished']==20,'unexpected controller state')
    check(not any((ROOT/p).exists() for p in ('STOP','USER-STOP','g1-feedback.json','g2-cases.json',
          'generation-2.json',TAG+'-started.json',TAG+'-cases.json')),'stop or repeat')
    check('engineering hold' in read('handoff-error.json')['detail'] and
          'batch interrupted' in read('controller-error10.json')['detail'],'unexpected hold')

def main(start):
    check_hold()
    cfg=runner.config()
    check(cfg==read('campaign.json') and digest(cfg)==read('checked10.json')['hash'],'campaign drift')
    a,b=runner.generate_round(1,None,[])
    models={'native':None,'a1':a,'b1':b}
    merged,receipt=prepare(cfg,models)
    transport10.install()
    with tempfile.TemporaryDirectory(dir=ROOT) as dn:
        import adapter, stream81
        d=Path(dn)
        c=merged[0]
        adapter.prepare_files(engine.make(c['row'],'parent',c['experiment'],c['policy']),d)
        stream81.adapt(d)
        shutil.copy(ROOT/'ops/test_recovery10.mjs',d)
        subprocess.run(['node','test_recovery10.mjs'],cwd=d,check=True,timeout=40)
    proof=_route(engine.gate)
    print('Verified',len(merged),len(receipt['attempts']),receipt['manifest'],proof,flush=True)
    if not start:
        locked(TAG+'-verified.json',receipt)
        return
    check(receipt==read(TAG+'-verified.json'),'recovery changed after verification')
    check_hold()
    archive=ROOT/'logs'/TAG
    archive.mkdir()
    shutil.copyfile(ROOT/'progress.json',archive/'progress.json')
    locked(TAG+'-started.json',dict(time=time.time(),pid=os.getpid(),proof=proof,receipt=receipt))
    # Only release the previously checked, self-created handoff marker.
    for name in ('controller-error10.json','handoff-error.json'):
        (ROOT/name).rename(archive/name)
    check((ROOT/'HOLD').samefile('feedback-armed.json') and
          not any((ROOT/n).exists() for n in ('STOP','USER-STOP')),'operator hold')
    (ROOT/'HOLD').rename(archive/'HOLD')
    # Keep the original queue, locks, slots, route checks and grading checks.
    # Only the G1 manifest and its output filenames differ from batch().
    retry = types.FunctionType(experiment.batch.__code__,
        dict(vars(experiment),cases=lambda *_:merged))
    def batch(config,phase,programs):
        if phase!='g1':
            return experiment.batch(config,phase,programs)
        check(config==cfg and programs==models,'G1 programs changed')
        rows=retry(config,TAG,programs)
        check(all(digest(read(ROOT/'runs'/k/'outcome.json'))==h
                  for k,h in receipt['retained'].items()),'prior score changed')
        return rows
    runner.batch=batch
    runner.summarize=summarize
    try:
        runner.launch('resume')
    except Exception:
        save('controller-error10.json',dict(time=time.time(),detail=traceback.format_exc()))
        raise

if __name__=='__main__':
    os.umask(0o077)
    check(sys.argv[1:] in (['check'],['start']),'mode')
    with open('handoff10.lock','a') as h, open('controller10.lock','a') as c:
        for f in (h,c):fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        main(sys.argv[1]=='start')
