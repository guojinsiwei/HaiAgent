"""One G2 recovery, preserving the prior selection and all physical receipts."""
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
from relay10 import _route
import transport_g2

TAG = 'g2-retry1'
PINS = {
    'campaign': '4b58b19614e7025cf5dfe1b5a14fbcf09be5a5d157cc05c801d7da01d4e667a3',
    'g1-retry1-cases': '58b35b28746c4cf11f7ce49c7dd9753b282d2d83ac3b50a2e0ddcde54fa5b1e8',
    'g1-retry1-results': '3569097872fafa65309c91430822c80e13bf3a210ad46044ca217be80053d54e',
    'g1-feedback': '8ed331d5d9f7cd53d0b78a8961d456393f85bce331724978fe8d16b1bf98a00f',
    'generation-2': 'b6c9391445a91fa6f69786d834745910a80c4731b42018db445bcdab81ad4d89',
    'g2-cases': '9ca063d3b71a07bde477e17f9f1cc509ddb1b609792895116b47dfd3729e1c10',
    'g2-handoff': 'b9ddd299c66620cb3790c3c011eaaa2641fbf15c9409070788aa6e96e03c5076',
}
PATCH = ('resume_g2.py', 'transport_g2.py', 'alias_g2.mjs', 'test_g2.mjs',
         'transport10.py', 'test_recovery10.mjs', 'relay_alias10.mjs')


def frozen(name):
    data = read(name+'.json')
    check(digest(data)==PINS[name], 'changed '+name)
    return data


def check_hold():
    hold = ROOT/'HOLD'
    check(hold.is_file() and not hold.is_symlink() and not Path('g2-handoff.json').is_symlink()
          and hold.samefile('g2-handoff.json') and read(hold)==frozen('g2-handoff'), 'unexpected hold')
    check(not any(os.path.lexists(ROOT/n) for n in (
        'STOP','USER-STOP','g2-feedback.json','g2-results.json','evaluation10.json',
        'validation-cases.json',TAG+'-cases.json',TAG+'-started.json')), 'stop or duplicate')
    p = read('progress.json')
    check(p['phase']=='g2' and p['status']=='held' and not p['waiting'] and not p['active']
          and p['finished']==20 and 'batch interrupted' in read('controller-error10.json')['detail'],
          'wait for the original workers to drain')


def verified(c):
    d = ROOT/'runs'/c['job']
    check(d.resolve()==d and read(d/'parent/job.json')==
          engine.make(c['row'],'parent',c['experiment'],c['policy']), 'job identity')
    z = experiment.verify(c,read(d/'outcome.json'))
    check(z['label']==c['label'], 'arm mismatch')
    return z


def prior():
    rows = frozen('g1-retry1-results')
    index = {r['task']:r['cases'] for r in rows}
    cases = frozen('g1-retry1-cases')
    check(len(cases)==sum(map(len,index.values()))==20 and len(index)==6, 'G1 scope')
    for c in cases:
        check(verified(c)==index[c['row']['id']][c['label']], 'changed G1 result')
    feedback = frozen('g1-feedback')
    check(feedback['selection']['selected']=='native' and
          frozen('generation-2')['intent']['feedback']==digest([feedback]), 'G2 parent or feedback')
    return rows, feedback


def prepare(cfg, programs):
    original = frozen('g2-cases')
    check(original==experiment.cases(cfg,'g2',programs), 'G2 candidate mismatch')
    marker = frozen('g2-handoff')
    expected = dict(marker['errors'])
    # Only the two recorded in-flight jobs can change during the drain.
    for key in marker['active']:
        z = read(ROOT/'runs'/key/'outcome.json')
        if z['status']=='error':
            check(z['reason'] in ('gpt_response_id_changed','invalid_gpt_tool_arguments',
                  'gpt_failed_missing_usage','gpt_stream_transport_error','gpt_responses_error_event'),
                  'new failure type '+key)
            expected[key] = z['reason']
    retained, attempts, merged = {}, {}, []
    for c in original:
        key = c['job']
        d = ROOT/'runs'/key
        a = d/'parent/audit'
        z = verified(c)
        if key not in expected:
            check(z['status']=='scored', 'additional error '+key)
            retained[key] = digest(z)
            merged.append(c)
            continue
        check(z['status']=='error' and z['reason']==expected[key]==read(a/'provider-stop.json')['reason']
              and z['official_present'] is False and not (a/'official.json').exists()
              and not (d/'parent/result.json').exists(), 'unexpected result '+key)
        exp = digest([TAG,c['experiment'],digest(z)])
        fresh = dict(c,experiment=exp,job=exp[:20])
        job = engine.make(c['row'],'parent',exp,c['policy'])
        check(job==dict(read(d/'parent/job.json'),experiment=exp,id=job['id']) and
              not any(job['prefix_'+k] for k in ('requests','tokens','spent','seconds')) and
              not os.path.lexists(ROOT/'runs'/fresh['job']), 'nonempty or changed retry')
        attempts[key] = dict(job=fresh['job'],task=job['task'],label=c['label'],reason=z['reason'],
                             original_receipts=hashfiles([d/'outcome.json',a/'host-ledger.jsonl',
                                                         a/'provider-events.jsonl']))
        merged.append(fresh)
    check(set(attempts)==set(expected) and 4<=len(attempts)<=6 and len(retained)+len(attempts)==20
          and len({c['job'] for c in merged})==20, 'scope')
    return merged,dict(campaign=digest(cfg),original=digest(original),manifest=digest(merged),
                       retained=retained,attempts=attempts,pins=PINS,
                       patch=hashfiles([ROOT/'ops'/n for n in PATCH]))


def main(start):
    check_hold()
    cfg = frozen('campaign')
    check(cfg==runner.config() and digest(cfg)==read('checked10.json')['hash'], 'configuration drift')
    rows1, feedback = prior()
    runner.summarize = summarize
    a,b = runner.generate_round(1,None,[])
    first = {'native':None,'a1':a,'b1':b}
    check(runner.feedback('g1',first,rows1,runner.plan_change(first,rows1,'native'))==feedback,
          'G1 feedback drift')
    a,b = runner.generate_round(2,None,[feedback])
    second = {'native':None,'a2':a,'b2':b}
    merged, receipt = prepare(cfg,second)
    transport_g2.install()
    with tempfile.TemporaryDirectory(dir=ROOT) as dn:
        import adapter, stream81
        d = Path(dn)
        c = merged[0]
        adapter.prepare_files(engine.make(c['row'],'parent',c['experiment'],c['policy']),d)
        stream81.adapt(d)
        for name in ('test_recovery10.mjs','test_g2.mjs'):
            shutil.copyfile(ROOT/'ops'/name,d/name)
            subprocess.run(['node',name],cwd=d,check=True,timeout=40)
    proof = _route(engine.gate)
    print('Verified',len(merged),len(receipt['attempts']),receipt['manifest'],proof,flush=True)
    if not start:
        locked(TAG+'-verified.json',receipt)
        return
    check(receipt==read(TAG+'-verified.json'), 'changed after verification')
    retry = types.FunctionType(experiment.batch.__code__,dict(vars(experiment),cases=lambda *_:merged))

    def existing_generation(n, incumbent, history):
        # No generator call is allowed on this restart, even if a file disappears.
        check(n in (1,2) and incumbent is None and history==([] if n==1 else [feedback]), 'generation drift')
        if n==1:
            check(digest(read('generation-1.json'))==cfg['first_generation'], 'G1 drift')
            return first['a1'],first['b1']
        frozen('generation-2')
        return second['a2'],second['b2']

    def batch(config,phase,programs):
        check(config==cfg, 'changed campaign')
        if phase=='g1':
            check(programs==first, 'G1 programs')
            return rows1
        if phase=='g2':
            check(programs==second, 'G2 programs')
            rows = retry(cfg,TAG,programs)
            check(all(digest(read(ROOT/'runs'/k/'outcome.json'))==v
                      for k,v in receipt['retained'].items()), 'retained score changed')
            return rows
        check(phase=='validation', 'unexpected phase')
        return experiment.batch(config,phase,programs)

    runner.generate_round = existing_generation
    runner.batch = batch
    check_hold()
    archive = ROOT/'logs'/TAG
    archive.mkdir()
    shutil.copyfile(ROOT/'progress.json',archive/'progress.json')
    locked(TAG+'-started.json',dict(time=time.time(),pid=os.getpid(),proof=proof,receipt=receipt))
    (ROOT/'controller-error10.json').rename(archive/'controller-error10.json')
    check((ROOT/'HOLD').samefile('g2-handoff.json') and read('HOLD')==frozen('g2-handoff') and
          not any(os.path.lexists(ROOT/n) for n in ('STOP','USER-STOP')), 'operator hold')
    (ROOT/'HOLD').rename(archive/'HOLD')
    try:
        runner.launch('resume')
    except Exception:
        save('controller-error10.json',dict(time=time.time(),detail=traceback.format_exc()))
        raise


def queue():
    # Wait for the existing controller to relinquish both locks. The original
    # workers retain their whole budgets and no other model slot is occupied.
    with open(TAG+'-queue.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        marker = frozen('g2-handoff')
        print('DRAIN',time.time(),marker['active'],flush=True)
        with open('handoff10.lock','a') as h, open('controller10.lock','a') as c:
            for f in (h,c):fcntl.flock(f,fcntl.LOCK_EX)
            check_hold()
        # Keep the preflight and paid controller in separate interpreters.
        cmd = [sys.executable,'-B','-u',str(Path(__file__).resolve())]
        subprocess.run(cmd+['check'],check=True,timeout=360)
        os.execv(sys.executable,cmd+['start'])


if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:]==['queue']:
        queue()
    check(sys.argv[1:] in (['check'],['start']), 'mode')
    with open('handoff10.lock','a') as h, open('controller10.lock','a') as c:
        for f in (h,c):fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        main(sys.argv[1]=='start')
