"""One writer, natural handover only. No stop changes, no replacement of an official score."""
from pathlib import Path
from types import SimpleNamespace
from collections import Counter
import os, sys, time, json, fcntl, math, subprocess
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import dispatch as d
from pinned import B,ROOT,ARMS,prepare,locks,require_mini_off,read,save,sha,serial,now,require
from preflight import gate,job
from verify15 import verify
from wire import redact
if __package__:
    from . import decision_feedback as feedback
else:
    import decision_feedback as feedback

PLAN='2d5271c245ab379230e483e28c6fe1746a187f5b4160164d1a88fef446b038f5'
OLDPID=1925784
START='504678804'
original_inspect=d.inspect
original_snapshot=d.snapshot
retry={}
preserved={}
def release():
    require((HERE==B/'maintenance' or (HERE==B/'standby2' and sys.argv[1:]!=['--wait'])) and read(B/'design.json')['id']==PLAN,'wrong release')
    files={f.name:sha(f.read_bytes()) for f in HERE.glob('*.py') if not f.is_symlink()}
    require(files==read(HERE/'manifest.json') and len(files)==5,'maintenance source drift')
    return sha(serial(files))

def old_alive():
    p=Path('/proc',str(OLDPID))
    try:
        meta=(p/'stat').read_text().split()
        if meta[21]!=START or meta[2]=='Z':return False
        require((p/'cwd').resolve(strict=True)==B and
                (p/'cmdline').read_bytes().endswith(b'\x00-Bu\x00dispatch.py\x00--run\x00'),'old dispatcher identity')
        return True
    except (ProcessLookupError,FileNotFoundError):return False

def load():
    require(not gate.held(),'stopped')
    d.plan,d.mem=prepare()
    p=d.plan
    require(p['id']==PLAN and len(p['jobs'])==150 and not p['inherited'] and
            (p['workers'],p['api_slots'],p['turns'],p['samples'])==(8,4,200,1),'wrong campaign')
    verify(p)
    proof=read(B/'offline-check.json')
    d.observations={x['point']:x['observations'] for x in proof['checks'] if x['arms']==list(ARMS)}
    d.points={pt['id']:pt for pt in p['points']}
    d.carried={}
    require(proof['verified']==PLAN and not proof['paid'] and set(d.observations)==set(d.points),'proof drift')

def validate_closed(rows,m,j,work,folder):
    pending={}
    done=[]
    for r in rows:
        require(r['plan']==PLAN and r['trial']==work['id'] and r['arm']==j[2] and
                r['phase']=='formal' and r['task']==d.points[j[0]]['task'] and r['branch']==folder,'wrong trial')
        if r['event']=='start':
            require(r['uid'] not in pending,'duplicate start')
            pending[r['uid']]=r
            continue
        require(r['physical']==len(done)+1 and r['event'] in ('ok','error') and
                r.get('unknown') is False and r.get('charge',-1)>=0,'unresolved charge')
        if r.get('posted'):
            first=pending.pop(r['uid'],None)
            proof=r['route']
            require(first and first['body_sha']==r['body_sha'] and first['physical']==r['physical']
                    and r.get('http')==200 and r.get('done') and r.get('tokens') and
                    r['endpoint']==gate.client.route.ENDPOINT and proof['peer']==gate.client.route.PIN
                    and proof['fallback'] is False and r['requested']==gate.CFG['model'] and
                    r['returned'] in (gate.CFG['model'],'deepseek-v4.1-flash-1214')
                    and r['thinking']=='disabled' and not r.get('reasoning_present')
                    and r['temperature']==(gate.TEMPS[j[2]] if r['role'] in gate.SOLVER else gate.AUX),'incomplete post')
        else:require(r['event']=='error' and not r['charge'],'unverified non-post')
        done.append(r)
    require(not pending and len(done)==len({r['uid'] for r in done})==m['physical']<=400
            and sum(r.get('tokens',0)for r in done)==m['tokens'] and m['solver']<=200
            and math.isclose(math.fsum(r['charge'] for r in done),m['spent'],abs_tol=1.e-9),'meter mismatch')
    return done

def reject(*a):raise ValueError('unverified response')
def audit(j,folder,containers):
    def get(name):return read(folder/(name+'.json'))
    require(folder==d.dest(j)/'attempt-01' and not folder.is_symlink()
            and all(not (folder/k).exists() for k in ('official.json','solved.json','assessment-error.json')),'not eligible')
    m=get('meter')
    rec=get('ready')
    work=get('job')
    err=get('interruption')
    idn=get('audit/device/identity')
    pt=d.points[j[0]]
    require(work==job(d.plan,j,'formal',1) and err['job']==j and err['stage']=='solve'
            and not err.get('hold') and err['error']==m['error'] and m['failed'] and not m['offline']
            and rec['sandbox'] not in containers and rec['plan']==PLAN and not rec['offline']
            and [rec['point'],rec['repeat'],rec['arm']]==j and rec['image']==pt['image']
            and rec['base_patch']==pt['patch'] and rec['history']==pt['history_hash']
            and idn['observations']==d.observations[j[0]] and idn['experiment']==PLAN and idn['prefix']==pt['prefix_hash']
            and idn.get('source')==(d.plan['v4'] if j[2]=='delta_v4' else None)
            and idn['memory']==(d.plan['memory'][pt['task']]['sha'] if j[2]=='rb' else None)
            and idn['solverTemperature']==gate.TEMPS[j[2]] and idn['samples']==1,'unconfirmed failure')
    log=folder/'physical.jsonl'
    rows=[json.loads(line) for line in log.read_bytes().splitlines()] if log.exists() else []
    correction=None
    if m['error']=='usage' and rows:
        raw=rows[-1]
        fixed=feedback.reconcile(gate.client,raw)
        rows[-1]=fixed
        correction=dict(uid=raw['uid'],request_id=raw['request_id'],raw_charge=raw['charge'],
                        known_tokens=fixed['tokens'],calculated_cny=fixed['charge'],output_tokens=0)
        # Validate against corrected copies, leaving the reservation and raw logs untouched.
        m=dict(m,tokens=m['tokens']+fixed['tokens'],spent=m['spent']-raw['charge']+fixed['charge'],
               error='empty completion')
    done=validate_closed(rows,m,j,work,str(folder.relative_to(B)))
    last=done[-1] if done else {}
    kind=last.get('error')
    solver=last.get('role') in gate.SOLVER
    require(kind in feedback._ERRORS and (solver or last.get('role')=='compaction')
            and last['step']+int(solver)==m['solver']
            and (kind==m['error'] or (kind=='invalid_tool_json' and m['error']=='repeated invalid tool JSON')),
            'other interruption')
    # Audit must not touch the live gate even if provenance is wrong.
    check=SimpleNamespace(client=gate.client,require=gate.require,CFG=gate.CFG,TEMPS=gate.TEMPS,_halt=reject,SOLVER=gate.SOLVER,AUX=gate.AUX)
    feedback._verify(check,last,work,{'max_tokens':last['max_tokens'],'role':last['role']})
    hashes={k:sha((folder/k).read_bytes()) for k in ('started.json','ready.json','interruption.json','job.json',
             'audit/device/identity.json','meter.json','workspace.diff','physical.jsonl')}
    return dict(job=j,role=last['role'],reconciliation=correction,reason=m['error'],prior_tokens=m['tokens'],prior_cost=m['spent'],hashes=hashes,
                old_turns=m['solver'],old_id=work['id'],new_id=job(d.plan,j,'formal',2)['id'])

def candidates():
    eligible={}
    quarantine=[]
    containers=set(subprocess.check_output(['docker','ps','-a','--format','{{.Names}}'],text=True,timeout=25).splitlines())
    for j in d.plan['jobs']:
        folder=d.dest(j)/'attempt-01'
        if not (folder/'interruption.json').exists():continue
        try:
            require(len(list(folder.parent.glob('attempt-*')))==1,'additional attempt')
            eligible[tuple(j)]=audit(j,folder,containers)
        except Exception as e:quarantine.append(dict(job=j,reason=redact(e)[:130]))
    return eligible,quarantine

def inspect(j):
    key=tuple(j)
    if key not in retry:return original_inspect(j)
    dirs=sorted(d.dest(j).glob('attempt-*'))
    require(1<=len(dirs)<=2 and all(not p.is_symlink() and p.name==f'attempt-{n:02d}'
             for n,p in enumerate(dirs,1)),'unexpected attempts')
    first=dirs[0]
    require(not any((first/k).exists() for k in ('solved.json','official.json','assessment-error.json'))
        and all(sha((first/k).read_bytes())==v for k,v in retry[key]['hashes'].items()),'first attempt drift')
    if len(dirs)==1:return 'new',2
    p=dirs[-1]
    require(read(p/'job.json')==job(d.plan,j,'formal',2),'wrong new attempt')
    if (p/'official.json').exists():
        g=read(p/'official.json')
        require(g['plan']==PLAN and [g['point'],g['repeat'],g['arm']]==j and g['score'] in (0,1) and
                g['patch_sha256']==sha((p/'workspace.diff').read_bytes()),'bad new grade')
        return 'graded',g['score']
    if (p/'solved.json').exists() and not (p/'assessment-error.json').exists():return 'grade',p
    require((p/'interruption.json').exists() or (p/'assessment-error.json').exists(),'unresolved attempt')
    return 'failed',None

def beat(phase,**kw):
    save(HERE/'heartbeat.json',dict(plan=PLAN,pid=os.getpid(),phase=phase,at=now(),**kw))

def snapshot(phase,**kw):
    original_snapshot(phase,**kw)
    beat(phase,scored=kw.get('scored'),pending=kw.get('pending'),failed=kw.get('failed'))

def final_state(s):
    require(s['plan']==PLAN and s['pid']==OLDPID and s['phase'] in ('complete','needs_review')
            and 'error' not in s and s['active']==[] and
            s['scored']+s['pending']+s['failed']==150,'not a clean handoff')

def watch():
    global retry
    file=(HERE/'maintenance.lock').open('a')
    fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)
    seal=release()
    require(not (HERE/'active.json').exists(),'already transferred')
    load()
    while old_alive():
        s=read(B/'state.json')
        require(s['plan']==PLAN and s['pid']==OLDPID and not gate.held(),'original paused or changed')
        beat('watching',observed_pid=OLDPID,scored=s.get('scored'),failed=s.get('failed'),pending=s.get('pending'))
        time.sleep(10)
    handles=locks()
    s=read(B/'state.json')
    final_state(s)
    require(not old_alive() and not gate.held() and seal==release(),'changed at handoff')
    load()
    retry,quarantine=candidates()
    for j in d.plan['jobs']:
        status,v=original_inspect(j)
        if status=='graded':
            g=d.dest(j)/'attempt-01/official.json'
            preserved[str(g.relative_to(B))]=sha(g.read_bytes())
    require(len(preserved)==s['scored'],'score reconciliation')
    d.inspect=inspect
    d.snapshot=snapshot
    feedback.install()
    gate.initialize(d.plan)
    counts=Counter(inspect(j)[0] for j in d.plan['jobs'])
    require(counts['graded']==s['scored'] and counts['new']+counts['grade']==s['pending']+len(retry),
            'attempt reconciliation')
    if not counts['new'] and not counts['grade']:
        beat('no_repairable_jobs',scored=s['scored'],quarantine=quarantine)
        return
    require(d.provider_ready() and not gate.held() and seal==release(),'gate changed')
    save(HERE/'active.json',dict(plan=PLAN,source=seal,pid=os.getpid(),at=now(),old=s,
         retained=preserved,restart=list(retry.values()),quarantine=quarantine,
         policy='All arms. At most one fresh attempt per confirmed pre-fix ungraded format interruption. '
                'No change to valid tool results or scores. Each rejected solver decision consumes one turn. Compaction retries use the original auxiliary temperature and physical budget.'))
    (B/'dispatch.pid').write_text(str(os.getpid())+'\n')
    d.emit(event='feedback_release',pid=os.getpid(),source=seal,counts=counts,restart=len(retry),held=len(quarantine))
    phase=d.dispatch()
    require(all(sha((B/k).read_bytes())==v for k,v in preserved.items()),'preserved score drift')
    save(HERE/'finished.json',dict(at=now(),plan=PLAN,retained=len(preserved),phase=phase,
       totals=Counter(inspect(j)[0] for j in d.plan['jobs']),cost=gate.spent()))

def check():
    seal=release()
    load()
    feedback.install()
    good,other=candidates()
    print(json.dumps(dict(manifest=seal,observed=old_alive(),valid=len(good),others=other[:10],
        counts=Counter(str(j[2])+'/'+v['reason'] for j,v in good.items()),preflight='verified'),ensure_ascii=True))

if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:]==['--check']:check()
    elif sys.argv[1:]==['--wait']:
        try:watch()
        except Exception as e:
            print(now(),'maintenance stopped',redact(e)[:240],flush=True)
            raise
    else:sys.exit('use --check or --wait')
