"""Resume the audited cohort only. Never replay previously scored or in-flight attempts."""
import runner as r
from dispatch25 import *
import fcntl,sys,os,threading,datetime
R=H/'recovery-20261221'
new=R/'runs'
stdout_lock=threading.Lock()
def say(*args):
    with stdout_lock:print(now(),*args,flush=True)
def blocked():
    return held() or any((R/k).exists()for k in ['HOLD','STOP','USER-STOP','provider-hold.json'])
def check_files(m):
    assert not blocked()
    assert m['dispatch']==sha((H/'dispatch25.py').read_bytes())
    for p,v in m['plan']['files'].items():assert sha(P(p).read_bytes())==v,p
def prepare(m):
    check_files(m)
    cfg=m['plan']['cfg']
    assert cfg==dict(group='normal',model='deepseek-v4.1-flash-1214',account_reasoning=True)
    assert m['experiment']==sha(serial(m['plan']))==read(H/'dispatch-end.json')['experiment']
    for k in ['smoke','canary']:assert read(H/(k+'.json'))['experiment']==m['experiment']
    passed=read(R/'probe/passed.json')
    assert passed['experiment']==m['experiment'] and passed['cfg']==cfg
    assert any(x['uid']==passed['uid'] and x['event']=='ok' and x['tokens']>0 and x['returned']==cfg['model'] for x in events(R/'probe/physical.jsonl'))
    r.rows,r.evaluate,r.host,r.launch=r.bench25.prepare_bench()
    r.plan=m['plan'];r.experiment=m['experiment']
    assert r.plan['rows']==r.rows and r.plan['profile']==r.gateway.profile(cfg)
    os.chdir(r.launch.ROOT)
    assert r.plan['source']=={p.name:sha(p.read_bytes())for p in (r.launch.ROOT/'native').glob('*.mjs')}
    assert sha((r.launch.ROOT/'assets/kz/node_modules/@deepseek-ai/dsh/package.json').read_bytes())=='0a85203e3e907dd2e3bec34324a2494758ca6cdee234b07090a7c8df0b11acac'
    assert m['schedule']==[r.make(row,a,'official')for row in r.rows for a in r.ARMS]
    redo=[];protected=[];grading=[];reasons=Counter()
    for j in m['schedule']:
        orig=H/'runs'/j['id'];old=read(orig/'outcome.json')
        assert old['task']==j['task'] and old['arm']==j['arm'] and old['experiment']==m['experiment']
        grade=orig/'audit/official.json'
        if grade.exists():
            g=read(grade)
            assert old['status']=='scored' and g['id']==j['task'] and g['score']==old['score'] in (0,1)
            protected.append(dict(original=j['id'],arm=j['arm'],task=j['task'],score=g['score'],sha=sha(grade.read_bytes())))
            continue
        assert old['status']=='engineering'
        if j['arm']=='ead' and j['task']=='tb21:query-optimize':
            assert old['error']=='verifier exit 124'
            grading.append(j);continue
        last=events(orig/'physical.jsonl')[-1]
        if last.get('http')==403 and 'balance' in last.get('error','').lower():why='balance'
        else:
            assert j['benchmark']=='swepro'and j['arm']=='delta_v4'and (orig/'audit/sandbox-timeout').exists() and last.get('error')=='The read operation timed out'
            why='gateway_timeout'
        reasons[why]+=1
        jid=sha(serial([j['id'],R.name,1]))
        redo.append(dict(j,id=jid,prior=j['id'],retry_reason=why))
    assert (len(protected),len(grading),len(redo))==(12,1,37)and reasons=={'balance':36,'gateway_timeout':1}
    assert all(j['prefix_seconds']==j['prefix_requests']==j['prefix_spent']==j['prefix_tokens']==0 for j in redo)
    assert len({j['id']for j in redo})==37
    # Pair the tasks with two interrupted arms first; keep the two pools equal in size.
    count=Counter(j['task']for j in redo)
    redo.sort(key=lambda j:-count[j['task']])
    return dict(experiment=r.experiment,original=sha((H/'campaign.json').read_bytes()),schedule=redo,protected=protected,grade_only=grading,
                reasons=dict(reasons),workers_per_arm=8,runner=sha(P(__file__).read_bytes()),cfg=cfg)
def watched_call(*args,**kw):
    reply,row=call(*args,**kw)
    if row.get('http')in (401,402,403) or row.get('error')in ('model mismatch','unexpected CDN','temperature mismatch'):
        save(R/'provider-hold.json',dict(time=now(),trial=row['trial'],uid=row['uid'],reason=row.get('error')))
    return reply,row
def trial(m,j):
    a=j['arm'];d=new/j['id'];audit=d/'audit'
    if d.exists()or blocked():return
    assert not (H/'runs'/j['prior']/'audit/official.json').exists()
    check_files(m)
    d.mkdir(exist_ok=False)
    save(d/'job.json',j)
    info=dict(arm=a,task=j['task'],id=j['id'],prior=j['prior'],experiment=j['experiment'],started=now())
    say('BEGIN',a,j['task'])
    try:
        def solve(spec):
            save(d/'solver-start.json',dict(time=now(),image=spec['image'],workspace=spec['workspace']))
            result=r.invoke(j,audit,spec)
            save(d/'solver-end.json',dict(time=now()))
            return result
        env=r.evaluate(j,audit,d/'scratch',solve)
        g=read(audit/'official.json');meter=read(d/'meter.json')
        info.update(totals(d))
        assert g['id']==j['task'] and g['score']in (0,1)
        assert 0<info['requests']<=400 and info['pending']==0 and info['complete']==meter['logical'] and not meter['failed']
        assert info['temps']and all(t==(curve(i)if a=='ead'else .3)for i,t in enumerate(info['temps']))
        info.update(status='scored',score=g['score'],environment=env)
    except Exception as e:
        (d/'engineering.log').write_text(traceback.format_exc())
        info.update(status='engineering',error=redact(str(e)),**totals(d))
    info.update(finished=now())
    save(d/'outcome.json',info)
    say(info['status'],a,j['task'],info.get('score',info.get('error')),info['tokens'])
def main():
    with (H/'dispatch.lock').open('a')as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        m=read(H/'campaign.json');q=prepare(m)
        c,pr=route.connect();c.close()
        say('CHECKED',len(q['protected']),len(q['grade_only']),Counter(j['arm']for j in q['schedule']),q['reasons'],pr['peer'])
        if sys.argv[1]=='check':return
        assert sys.argv[1]=='start'
        file=R/'campaign.json'
        if file.exists():
            assert read(file)==q
            for j in q['schedule']:
                d=new/j['id']
                assert not d.exists() or (d/'outcome.json').exists(),'unreconciled trial'
        else:
            assert not new.exists()
            save(file,q)
        new.mkdir(exist_ok=True)
        r.gateway.call=watched_call
        save(R/'start.json',dict(pid=os.getpid(),start=now(),peer=pr,source=m['experiment']))
        with cf.ThreadPoolExecutor(8)as e,cf.ThreadPoolExecutor(8)as v:
            pools=dict(ead=e,delta_v4=v)
            work=[pools[j['arm']].submit(trial,m,j)for j in q['schedule']]
            for f in cf.as_completed(work):f.result()
        save(R/'end.json',dict(ended=now(),blocked=blocked()))
        say('END',blocked())
if __name__=='__main__':main()

