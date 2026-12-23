"""Terminal limits end solving. Only sealed, unscored workspaces enter the scorer."""
from dispatch25 import *
import datetime as dt,os,fcntl,shutil,sys,stat,bench25
from concurrent.futures import ThreadPoolExecutor
R=H/'recovery-20261221'
D=R/'cutoff'
def require(expr,msg):
    if not expr:raise RuntimeError(msg)
def elapsed(a,b):return (dt.datetime.fromisoformat(b)-dt.datetime.fromisoformat(a)).total_seconds()
def reason(wall,elapsed_secs,timeout,stop,requests,tools,spent,budget,outer_error):
    if (timeout==wall or stop=='wall' or outer_error=='provider or time limit stop') and elapsed_secs>=wall-1:
        if (timeout==wall or stop in ('','wall','rejected','The read operation timed out')):return 'time'
    if spent>=budget['costPolicy']['limitCny']-0.000001 and stop=='budget limit':return 'cost'
    if tools>budget['maxTools'] and not stop:return 'tools'
    return None
def request_cap(folder,limit,stop,error):
    """Account for a failed dial before POST and a local DSH refusal before request 401."""
    a=folder/'audit'
    meter=read(folder/'meter.json')
    if meter['physical']!=limit:return None
    raw=events(folder/'physical.jsonl')
    end=[r for r in raw if r['event'] in ('ok','error')]
    if len(end)!=limit or end[-1]['event']!='ok':return None
    if [r['physical'] for r in end]!=list(range(1,limit+1)):return None
    start=[r['uid']for r in raw if r['event']=='start']
    posted=[r['uid']for r in end if r['posted']]
    if start!=posted or len(set(r['uid']for r in end))!=limit:return None
    if any(r['trial']!=folder.name for r in end):return None
    if any(r.get('http') in (400,401,402,403) for r in end):return None
    ledger=events(a/'host-ledger.jsonl')
    if [r.get('uid')for r in ledger if r['event'] in ('ok','error')]!=[r['uid']for r in end]:return None
    blocked=False
    if stop in ('budget limit','rejected') and meter['failed']:
        blocked=(ledger[-1]['event']=='request' and ledger[-1]['logical']==meter['logical']==end[-1]['logical']+1)
    elif not stop and not meter['failed'] and error=='solver stopped 1':
        tail=events(a/'dsh.jsonl')[-2:]
        blocked=(len(tail)==2 and tail[-1]['type']=='final' and tail[0].get('phase')=='turn_end'
                 and (tail[0].get('reason') or {}).get('kind')=='blocked' and ledger[-1]['event']=='ok'
                 and meter['logical']==end[-1]['logical'])
    if blocked:return dict(attempts=limit,posted=len(posted),prepost_errors=limit-len(posted),
        signal='gateway' if stop else 'dsh')
    return None
def check(j,folder,plan):
    p=folder/'outcome.json';a=folder/'audit'
    if not p.is_file() or (a/'official.json').exists():return
    st=read(p)
    if st['status']!='engineering' or not (folder/'solver-start.json').exists():return
    require(read(folder/'job.json')==j and st['id']==j['id']==folder.name and st['task']==j['task'] and st['arm']==j['arm'],'identity')
    identity=read(a/'identity.json')
    require(identity['worker']==plan['files'][str(H/'worker.mjs')] and identity.get('source')==j['source'] and identity['profile']==plan['profile'] and identity['experiment']==st['experiment']==j['experiment'],'source')
    start=read(folder/'solver-start.json')
    sec=elapsed(start['time'],st['finished'])
    stop=read(a/'provider-stop.json')['reason']if (a/'provider-stop.json').is_file()else ''
    timeout=int((a/'sandbox-timeout').read_text())if(a/'sandbox-timeout').is_file()else 0
    t=totals(folder)
    require(t['requests']==st['requests'] and t['complete']>0 and not t['pending'] and t['tokens']==st['tokens'],'ledger')
    why=reason(j['wall'],sec,timeout,stop,t['requests'],t['tools'],t['spent'],plan['profile'],st['error'])
    if not why:
        proof=request_cap(folder,plan['profile']['maxRequests'],stop,st['error'])
        if proof:
            why='requests'
            t['cap_proof']=proof
    if not why:return
    return dict(limit=why,elapsed=sec,stop=stop,sandbox_timeout=timeout,original_status=st['status'],**t)
def fingerprint(loc):
    import hashlib
    require(loc.is_dir() and not loc.is_symlink(),'snapshot root')
    h=hashlib.sha256()
    for f in sorted(loc.rglob('*')):
        z=f.lstat()
        if stat.S_ISLNK(z.st_mode):value=os.readlink(f)
        elif stat.S_ISDIR(z.st_mode):value='folder'
        elif stat.S_ISREG(z.st_mode):
            with f.open('rb')as fd:value=hashlib.file_digest(fd,'sha256').hexdigest()
        else:raise RuntimeError('special entry in snapshot')
        h.update(serial([str(f.relative_to(loc)),z.st_mode,value]))
    return h.hexdigest()
def copy_tree(src,dst):
    expected=fingerprint(src)
    require(not dst.exists(),'new destination required')
    shutil.copytree(src,dst,symlinks=True)
    require(fingerprint(dst)==expected==fingerprint(src),'workspace changed')
    return expected
def app_grade(j,row,src,out):
    world=out/'world';grade=out/'grade';grade.mkdir()
    data=launch.META['app_data'].resolve();img=row['image_id'];task=row['task']
    require(any(f.is_file() for f in (src/'scratch/world').rglob('*')),'missing world snapshot')
    original=copy_tree(src/'scratch/world',world)
    public=src/'scratch/public'
    prompt=(src/'scratch/work/EVO_TASK.md').read_text()
    code=[host.APP/p for p in ('world_server.py','appworld_guard.py','client.py','grade.py')]
    env=host.digest([task,img,prompt,[sha(p.read_bytes())for p in code],[(str(p.relative_to(public)),sha(p.read_bytes()))for p in sorted(public.rglob('*'))if p.is_file()]])
    require(env==envs[j['task']],'app image or environment mismatch')
    save(out/'snapshot.json',dict(world=original,environment=env))
    host.docker('run','--rm','--network','none',*host.isolated(),*host.bind(data,'/appworld/data'),*host.bind(world,'/appworld/experiments',False),*host.bind(grade,'/result',False),*host.bind(host.APP/'grade.py','/grade.py'),img,'python','/grade.py',task,timeout=300)
    grade_score=host.app_score(read(grade/'result.json'))
    require(grade_score in (0,1),'bad app reward')
    save(out/'audit/official.json',dict(id=j['task'],score=int(grade_score)))
    return env
def grade(j,src,out,meta):
    row=by_task[j['task']];audit=out/'audit';scratch=out/'scratch'
    require(read(src/'solver-start.json')['image']==row['image_id'],'image')
    require(not (src/'audit/official.json').exists(),'already graded')
    audit.mkdir()
    save(out/'source.json',dict(job=j,started=now(),script=sha(P(__file__).read_bytes()),metadata=meta,origin=str(src),
        hashes={k:sha((src/k).read_bytes()) for k in ('job.json','outcome.json','audit/identity.json','audit/dsh.jsonl','physical.jsonl')}))
    print(now(),'GRADING',j['arm'],j['task'],meta['limit'],flush=True)
    def restore(spec):
        # The unmodified evaluator has just materialized its pinned starter.
        # Swap in an exact copy of the stopped agent's final tree, preserving deletions.
        work=scratch/'work'
        require(work.is_dir() and not work.is_symlink() and not (out/'starter').exists(),'expected fresh starter')
        if j['benchmark'] in ('swepro','sweverified'):
            require(read(audit/'checkout.json')==read(src/'audit/checkout.json'),'base commit or task drift')
        work.rename(out/'starter')
        original=copy_tree(src/'scratch/work',work)
        save(out/'snapshot.json',dict(work=original,image=spec['image'],workspace=spec['workspace'],solver_calls=0))
        return True
    if j['benchmark']=='appworld':env=app_grade(j,row,src,out)
    else:env=evaluate(j,audit,scratch,restore)
    g=read(audit/'official.json')
    require(env==envs[j['task']] and g['id']==j['task'] and g['score']in (0,1),'bad official evidence')
    require(not (src/'audit/official.json').exists(),'conflicting raw grade')
    result=dict(read(src/'outcome.json'),status='scored',environment=env,score=g['score'],cutoff=meta['limit'],scored_at=now(),additional_requests=0)
    result['original_error']=result.pop('error',None)
    save(out/'outcome.json',result)
    print(now(),'SCORED',j['arm'],j['task'],g['score'],flush=True)
def process(j,plan,mode):
    src=R/'runs'/j['id'];out=D/j['id']
    if out.exists() or not (src/'outcome.json').exists() or (src/'audit/official.json').exists():return
    if held() or (D/'STOP').exists():return
    created=False
    try:
        require(not (H/'runs'/j['prior']/'audit/official.json').exists(),'protected original')
        meta=check(j,src,plan)
        if not meta:return
        if mode=='check':
            print('ELIGIBLE',j['arm'],j['task'][:56],meta['limit'],meta['requests'],meta.get('cap_proof'),flush=True)
            return
        out.mkdir()
        created=True
        grade(j,src,out,meta)
    except Exception:
        err=traceback.format_exc()
        print(err,flush=True)
        if created:save(out/'error.json',dict(time=now(),detail=err[-2000:]))
def main(mode):
    global evaluate,host,launch,by_task,envs
    D.mkdir(exist_ok=True)
    lock=(D/'watch.lock').open('a')
    if mode!='check':fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    m=read(H/'campaign.json');q=read(R/'campaign.json');plan=m['plan']
    require(q['original']==sha((H/'campaign.json').read_bytes()) and q['experiment']==m['experiment']==sha(serial(plan)),'campaign')
    for k,v in plan['files'].items():require(sha(P(k).read_bytes())==v,k)
    rows,evaluate,host,launch=bench25.prepare_bench()
    os.chdir(launch.ROOT)
    require(rows==plan['rows'],'catalog')
    by_task={r['id']:r for r in rows}
    envs=bench25._cohort()[1]
    print(now(),'READY',mode,len(q['schedule']),os.getpid(),flush=True)
    while True:
        finished=(R/'end.json').exists()
        with ThreadPoolExecutor(max_workers=5)as pool:
            list(pool.map(lambda j: process(j,plan,mode),q['schedule']))
        if mode!='watch' or finished or held()or (D/'STOP').exists():break
        time.sleep(15)
    print(now(),'END',mode,flush=True)
if __name__=='__main__':
    require(len(sys.argv)==2 and sys.argv[1] in ('check','once','watch'),'mode')
    main(sys.argv[1])

