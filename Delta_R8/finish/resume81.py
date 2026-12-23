"""Add only a verified, read-only page replay to the two blocked openings."""
import fcntl,hashlib,json,os,sys,time,traceback
from pathlib import Path
import engine,validate81 as ctl
from engine import ROOT,read,lines,digest,check,save
from run61 import freeze,verified
from preflight_g2 import key

HERE=Path(__file__).resolve().parent
TASK='swegym:bokeh__bokeh-13800'
INVENTORY='444c2d0d31973fbb4e741fbfeb99602c0621ba409b387d3ac85b574cdfc9b250'
original=engine.prepare_files

def record():
    desc=read('plan-g2.json')['descriptors'][TASK]
    a=Path(desc['path'])/'parent/audit'
    tape=read(a/'tape.json')
    obs=tape['state']['observations'][0]
    check(tape['state_sha256']==desc['prefix']['state_sha'] and obs['tool']=='glob'
          and not obs['complete'] and not obs['error'],'unexpected origin')
    data=lines(a/'dsh.jsonl')[:9]
    row,=[r for r in data if r.get('type')=='tool_result' and
          r.get('callId','').split('|')[0]==obs['call_id']]
    check(hashlib.sha256(row['result'].encode()).hexdigest()==obs['stdout_sha256'],'historic page')
    return dict(id=row['callId'],text=row['result'],inventory=INVENTORY)

def overlay(job,tmp):
    out=original(job,tmp)
    if job['task']!=TASK:return out
    check(job['arm']=='child' and job['split']=='validation','unexpected replay')
    rec=record()
    check(read('glob81-lock.json')==binding(rec),'page adapter drift')
    scout=tmp/'host/transport.mjs'
    src=scout.read_text()
    marker="let surveying=true;ctx.on('tools/execute',async(exec,next)=>{"
    check(src.count(marker)==1,'adapter changed')
    (tmp/'host/glob81.mjs').write_bytes((HERE/'glob81.mjs').read_bytes())
    hook="""ctx.on('tools/post-execute',async(exec,result,next)=>{
        const decision=await next();
        if(!surveying || exec.name!=='glob' || decision.kind!=='accept' ||
            decision.content!==undefined || decision.value!==undefined)return decision;
        const page=restore(config.directory,exec,result,RECORD);
        return page===result?decision:{...decision,content:page.content};
    });
    """
    scout.write_text("import {restore} from './glob81.mjs';\n"+src.replace(marker,
        hook.replace('RECORD',json.dumps(rec))+marker))
    return out

def binding(rec):
    return dict(opening=digest(rec),protocol=digest(read('finish-protocol.json')),
                assignment=digest(read('validation81-lock.json')),
                sources={k:ctl.budget81.sha(HERE/k) for k in ['resume81.py','glob81.mjs']})

def retry(mode):
    check(mode in ('check','launch'),'mode')
    with open('finish.lock','a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        check(ctl.protocol()==read('finish-protocol.json'),'protocol drift')
        plan=read('plan-g2.json')
        jobs,assignment=ctl.schedule(plan,read('completed-g3.json'),read('completed-r8-g3.json'))
        lock=read('validation81-lock.json')
        check(assignment==lock['assignment'] and digest(jobs)==lock['jobs'] and
              not any((ROOT/'runs'/key(c)).exists() for c in jobs),'started or changed')
        cases=[c for c in jobs if c['task']==TASK]
        check(len(cases)==2 and all(verified(c) for c in jobs if c not in cases),'other failure')
        for c in cases:
            d=ROOT/'preflight'/key(c)
            failure=next(p for p in d.glob('offline-*/receipt.json')
                         if read(p).get('reason')=='prefix_state_mismatch')
            work=failure.parent/'scratch/work'
            manifest=sorted(p.relative_to(work).as_posix() for p in work.rglob('*')
                            if '.git' not in p.relative_to(work).parts and p.is_file())
            check(len(manifest)==5641 and hashlib.sha256('\n'.join(manifest).encode()).hexdigest()==INVENTORY,
                  'clean checkout mismatch')
        pin=binding(record())
        if mode=='check':
            save('glob81-lock.json',pin)
            ctl.engine.setup()
            check(len(ctl.offline(cases))==2,'recheck failed')
        check(read('glob81-lock.json')==pin,'adapter mismatch')
        for c in cases:
            a=Path(read(ROOT/'preflight'/key(c)/'result.json')['folder'])/'audit'
            proof=read(a/'glob-page-proof.json')
            check(verified(c) and proof['inventory']==INVENTORY and
                  read(a/'prefix-proof.json')['state_sha256']==c['prefix']['state_sha'],'state drift')
        check(all(verified(c) for c in jobs),'incomplete')
        print('VERIFIED 16/16',flush=True)
        if mode=='launch':
            if (ROOT/'finish-error.json').exists():
                fail=read('finish-error.json')
                check('incomplete validation preflight' in fail['error'],'different failure')
                (ROOT/'finish-error.json').rename(ROOT/('preflight-fault-'+str(fail['time'])+'.json'))
            freeze('validation-opening81.json',pin)
            try:ctl.launch()
            except Exception:
                save('finish-error.json',dict(time=time.time(),error=traceback.format_exc()))
                raise

if __name__ in ('__main__','__mp_main__'):
    os.umask(0o077)
    engine.prepare_files=overlay
    if __name__=='__main__':retry(sys.argv[1])
