"""One clean replacement per explicitly verified engineering failure in R11."""
from pathlib import Path
import os,sys,time,fcntl,contextlib,subprocess,shutil,tempfile,traceback,hashlib
from concurrent.futures import ThreadPoolExecutor,as_completed
from collections import Counter
from engine import ROOT,read,save,lines,check,digest,make
from design10 import locked,hashfiles
import experiment10 as ex
import engine,transport_g2,transport11
from boot10 import setup,route

SRC=ROOT.parent/'delta-evo-r11-20261217'
HOLD_SHA='648fa79b10ed04754138304debc2bb14958227e4b3938d828a08e4836a049e88'
ID='gpt_response_id_changed'
FAILED={'54f0b33a8df90edb2f1f':ID,'60f281e3044e3f3d75b6':ID,
        'f538ed7d34ea764eeccb':ID,'ef1a2d9fa384b432818b':'gpt_responses_error_event',
        'fe90fe866b0dae555fb8':'gpt_failed_missing_usage','3e5de1505d50b01a0687':'RuntimeError'}
def scope():
    check(ROOT==Path.cwd() and ROOT==SRC.with_name(SRC.name+'-repair1'),'scope')
    check(not ex.blocked() and not any(os.path.lexists(SRC/k) for k in
          ('USER-STOP','STOP','repair11-started.json','repair11-result.json')) and
          digest(read(SRC/'HOLD'))==HOLD_SHA,'operator stop, competing retry or different fault')
    p=read(SRC/'progress.json')
    check(p['status']=='held' and p['finished']==16 and not p['waiting'] and not p['active']
          and p['errors']==Counter(FAILED.values()),'source still running or failures changed')
    check(not os.path.lexists(SRC/'runs'/read(SRC/'repair11-plan.json')['case']['job']),'old retry started')

def verify_failure(c,a):
    reason=FAILED[c['job']]
    q=lines(a/'provider-events.jsonl')
    h=lines(a/'host-ledger.jsonl')
    by=lambda key:[x for x in q if x['event']==key]
    req=by('request')
    keys=[x['lease'] for x in req]
    check(len(set(keys))==len(keys) and keys==[r['lease'] for r in h if r['event']=='reserved']
          and all(x['requested_model']==engine.gate.MODEL and x['peer']==engine.gate.PEER for x in req),
          'request identity')
    paid=[(e['lease'],e['usage']) for e in h if e['event']=='settled']
    check(paid==[(e['lease'],e['usage']) for e in by('settlement_accepted')],'ledger drift')
    unknown=[x['lease'] for x in h if x['event']=='reconciliation_required']
    check(keys==[x[0] for x in paid]+unknown,'unaccounted request')
    if reason=='RuntimeError':
        proof=SRC/'grade5177-diagnostic.json'
        check(hashlib.sha256(proof.read_bytes()).hexdigest()=='e64bd0bb238ef808b36b16657b1fecb542776e5315dce8386d9aa78b08bf62c2'
              and read(proof)['requires_fresh_attempt'] and read(proof)['conflict_reproduced']
              and read(proof)['job']==c['job'] and not unknown and read(a/'pair-transport.json')['ok']
              and read(a.parent/'scratch/grader.json')['issues']==['test_patch_conflict','official_patch_not_applied'],
              'grade conflict not reproduced')
    else:
        end=by('response')[-1]
        check(read(a/'provider-stop.json')['reason']==end['code']==reason and
              end['lease']==keys[-1] and not any(x['lease']==keys[-1] for x in by('release')),'response already delivered')
        if reason==ID:
            check(not unknown and all(x.get('binding_failure')=='extra_item' for x in by('response')[-2:])
                  and req[-1]['attempt']==1 and req[-1]['retryOf']==keys[-2],'other ID issue')
        else:
            check(unknown==[keys[-1]] and end['error_code']=='upstream_error'
                  and not by('reconciliation_required')[-1]['output_delivered'],'uncertain wire')
    return dict(requests=len(keys),settled=len(paid),unknown=len(unknown),
                settled_micro_cny=next((x['spent'] for x in reversed(h) if x['event']=='settled'),0))

def plan():
    scope()
    cfg=read(SRC/'campaign.json')
    check(digest(cfg)=='47a91d609d850b0f12e01d6f4989daed4963c878f0a512d3650d0989bb17f716'
          and cfg['source']==ex.signature() and digest(read('evolved11.json'))==cfg['evolution'],'source')
    cases=read(SRC/'validation-cases.json')
    check(cases==ex.cases(cfg,'validation',dict(native=None,r11=read('evolved11.json')['candidates'][0])),
          'manifest')
    jobs=[];keep={};incident={}
    for c in cases:
        key=c['job']; d=SRC/'runs'/key; a=d/'parent/audit'
        z=read(d/'outcome.json');j=read(a.parent/'job.json')
        check(read(d/'assignment.json')==c and z['job']==key and z['experiment']==c['experiment']
              and z['task']==c['row']['id'] and z['label']==c['label']
              and j==make(c['row'],'parent',c['experiment'],c['policy']),'incorrect origin')
        if key not in FAILED:
            check(z['status']=='scored' and z['score'] in (0,1) and
                  read(a/'official.json')==dict(id=z['task'],score=z['score']) and
                  read(a.parent/'result.json')['environment']==z['environment'],'retained score')
            keep[key]=digest(z)
            continue
        check(z['status']=='error' and z['reason']==FAILED[key] and z['official_present'] is False and
              not (a/'official.json').exists() and not (a.parent/'result.json').exists(),'graded or altered')
        entry=verify_failure(c,a)
        exp=digest([ROOT.name,c['experiment'],digest(z)])
        new=dict(c,job=exp[:20],experiment=exp)
        fresh=make(c['row'],'parent',exp,c['policy'])
        check(fresh==dict(j,id=fresh['id'],experiment=exp) and not any(
            fresh['prefix_'+k] for k in ('seconds','tokens','requests','spent')),'dirty counter')
        jobs.append(new)
        incident[key]=dict(new=new['job'],origin=digest(z),reason=FAILED[key],**entry)
    check(len(keep)==10 and set(incident)==set(FAILED) and
          Counter(c['label'] for c in jobs)=={'native':3,'r11':3} and
          len({c['job'] for c in jobs})==6,'attempts')
    hashes=hashfiles([ROOT/'ops'/s for s in ('transport11.py','transport_g2.py','transport10.py',
        'alias_g2.mjs','relay_alias10.mjs','test_wire11.mjs','test_g2.mjs','test_recovery10.mjs','recover_six11.py')])
    return dict(base=digest(cfg),source=cfg['source'],adapter=hashes,attempts=incident,retained=keep,cases=jobs)

def install():
    setup()
    transport_g2.install()
    prepare=engine.prepare_files
    def overlay(job,tmp):
        mounts=prepare(job,tmp)
        transport11.adapt(tmp)
        return mounts
    engine.prepare_files=overlay

def preflight(info):
    for image in {c['row']['image_id'] for c in info['cases']}:check(ex.host.image_id(image)==image,'missing image')
    for i,c in enumerate(info['cases']):
        with tempfile.TemporaryDirectory(dir=ROOT) as t:
            d=Path(t)
            engine.prepare_files(make(c['row'],'parent',c['experiment'],c['policy']),d)
            check(read(d/'policy.json')==c['policy'],'wrong policy')
            if i==0:
                for test in ('test_recovery10.mjs','test_g2.mjs','test_wire11.mjs'):
                    shutil.copyfile(ROOT/'ops'/test,d/test)
                    subprocess.run(['node',test],cwd=d,check=True,timeout=60)
    proof=route()
    locked('recovery11.json',info)
    save('checked11.json',dict(hash=digest(info),proof=proof))
    print('READY',digest(info),len(info['cases']),len(info['retained']),proof,flush=True)

def summarize(info,done):
    mapping={k:v['new'] for k,v in info['attempts'].items()}
    byid={}
    for c in read(SRC/'validation-cases.json'):
        key=c['job'];task=c['row']['id']
        r=byid.setdefault(task,dict(task=task,split='validation',domain=c['row']['benchmark'],cases={}))
        if key in mapping:
            if mapping[key] not in done:continue
            z=done[mapping[key]]
        else:
            z=read(SRC/'runs'/key/'outcome.json')
            check(digest(z)==info['retained'][key],'source outcome changed')
        r['cases'][c['label']]=z
    valid=[x for x in byid.values() if len(x['cases'])==2]
    both=['native','r11']
    out=ex.report(valid,both,'validation')
    out['pending_pairs']=8-len(valid)
    out['by_benchmark']={b:ex.report([x for x in valid if x['domain']==b],both,'validation')
                         for b in ('swegym','appworld')}
    save('merged11.json',dict(rows=list(byid.values()),summary=out))
    return out

def run(info):
    check(info==read('recovery11.json') and digest(info)==read('checked11.json')['hash'],'changed after check')
    check(not (ROOT/'runs').exists() and not (ROOT/'campaign.json').exists(),'duplicate start')
    cfg=read(SRC/'campaign.json')
    cfg.update(name=ROOT.name,max_jobs=6,repair=digest(info))
    proof=route()
    scope()
    locked('campaign.json',cfg)
    locked('recovery-started.json',dict(time=time.time(),pid=os.getpid(),proof=proof,intent=digest(info)))
    (ROOT/'runs').mkdir()
    done={}
    todo=info['cases']
    def status():
        errors=Counter(x['reason'] for x in done.values() if x['status']=='error')
        active=[c['job'] for c in todo if c['job'] not in done]
        summary=summarize(info,done)
        save('progress.json',dict(active=active,waiting=[],phase='validation-repair1',time=time.time(),
            finished=len(done),errors=errors,status='running' if active else 'needs_inspection'
            if errors else 'complete',summary=summary))
        if not active:
            locked('evaluation11-results.json',summary)
            print('DONE',summary,flush=True)
    def execute(c):
        scope()
        return ex.run_one(c)
    status()
    with ThreadPoolExecutor(cfg['workers']) as pool:
        submitted=[pool.submit(execute,c) for c in todo]
        for future in as_completed(submitted):
            z=future.result()
            done[z['job']]=z
            status()

if __name__=='__main__':
    os.umask(0o077)
    check(sys.argv[1:] in (['check'],['start']),'mode')
    with contextlib.ExitStack() as stack:
        for folder,k in ((ROOT,'recover-six.lock'),(SRC,'share11.lock'),(SRC,'repair11.lock'),
                         (SRC,'controller11.lock'),(SRC.parent/'delta-evo-r10-20261217','controller10.lock')):
            fd=stack.enter_context((folder/k).open('a' if folder==ROOT else 'r'))
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        info=plan()
        install()
        if sys.argv[1]=='check':preflight(info)
        else:run(info)
