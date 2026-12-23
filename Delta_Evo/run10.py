"""Two bounded generations. Whole-task holdout outcomes never return to the generator."""
from experiment10 import *
from generate10 import validate

def feedback(phase,programs,rows,stats):
    totals=defaultdict(Counter);comparisons=[]
    for row in rows:
        check(row['split']=='train','validation feedback')
        if any(row['cases'][k]['status']!='scored' for k in programs):continue
        cases={}
        for arm in programs:
            z=row['cases'][arm]
            metrics=summarize(ROOT/'runs'/z['job']/'parent/audit')
            totals[arm].update(metrics)
            cases[arm]=dict(passed=z['score'],**{k:metrics[k] for k in (
                'failures','repeats','misses','stalls','planner_failures','evo_started',
                'evo_committed','evo_switched','evo_skipped','evo_followed','after_failures','after_public_passes')})
        comparisons.append(dict(domain=row['domain'],cases=cases))
    return dict(generation=phase,programs=programs,selection=stats,
                totals={k:dict(v) for k,v in totals.items()},comparisons=comparisons)

def plan_change(programs,rows,parent):
    stats=select(rows,list(programs),parent)
    replicates=[r for r in rows if 'repeat_native' in r['cases']]
    stats['native_retest']=report(replicates,['native','repeat_native'],'train')
    return stats

def launch(mode):
    os.umask(0o077)
    setup()
    cfg=config()
    check(mode in ('check','start','resume'),'mode')
    check((ROOT/'campaign.json').exists()==(mode=='resume'),'unexpected existing experiment')
    if mode=='check':
        first=generate_round(1,None,[])
        check(digest(read('generation-1.json'))==cfg['first_generation'],'proposal drift')
        subprocess.run(['node','--test','workflow10.test.mjs'],env={**os.environ,'CANDIDATES':'generation-1.json'},check=True)
        subprocess.run([sys.executable,'-B','-m','unittest','-q','test_diagnostics10','test_relay10',
                        'test_selection10','test_generate10'],check=True)
        programs={'native':None,'a1':first[0],'b1':first[1]}
        for c in cases(cfg,'g1',programs):
            job=engine.make(c['row'],'parent',c['experiment'],c['policy'])
            check(job['source']==(NATIVE if c['policy']['workflow'] is None else engine.SOURCE),'wrong baseline')
        proof=route()
        save('checked10.json',dict(hash=digest(cfg),route=proof))
        print('CHECKED',digest(cfg),flush=True)
        return
    check(read('checked10.json')['hash']==digest(cfg),'configuration drift')
    locked('campaign.json',cfg)
    (ROOT/'runs').mkdir(exist_ok=mode=='resume')
    parent='native';incumbent=None;history=[]
    complete=True
    for n in (1,2):
        phase='g'+str(n)
        check(not blocked() and signature()==cfg['source'],'hold or code drift')
        save('progress.json',dict(phase='design-'+phase,time=time.time(),active=[],waiting=[],status='generating'))
        a,b=generate_round(n,incumbent,history)
        if n==2:
            subprocess.run(['node','--test','workflow10.test.mjs'],env={**os.environ,'CANDIDATES':'generation-2.json'},check=True)
        programs={'native':None,parent:incumbent,'a'+str(n):a,'b'+str(n):b}
        check(len({fingerprint(p) for p in programs.values()})==len(programs),'duplicate executable')
        rows=batch(cfg,phase,programs)
        stats=plan_change(programs,rows,parent)
        complete &= stats['adequate']
        history.append(locked(phase+'-feedback.json',feedback(phase,programs,rows,stats)))
        print('SELECT',phase,stats,flush=True)
        parent=stats['selected'];incumbent=programs[parent]
    # If native won, the strongest non-native challenger is evaluated as a diagnostic,
    # with no replacement of native and no new training on holdout results.
    challenger=parent if incumbent else stats['challenger']
    program=programs[challenger]
    locked('evaluation10.json',dict(chosen=parent,challenger=challenger,diagnostic=incumbent is None,
        training_adequate=complete,workflow=program,fingerprint=fingerprint(program),history=digest(history)))
    rows=batch(cfg,'validation',{'native':None,challenger:program})
    summary=report(rows,['native',challenger],'validation')
    w=summary['arms'][challenger]
    summary.update(challenger=challenger,diagnostic=incumbent is None,by_benchmark={
        domain:report([r for r in rows if r['domain']==domain],['native',challenger],'validation')
        for domain in ('appworld','swegym')},eligible=bool(complete and incumbent and not summary['missing'] and w['won']>w['lost']))
    locked('evaluation10-results.json',summary)
    save('progress.json',dict(phase='validation',time=time.time(),active=[],waiting=[],
        status='complete' if not summary['missing'] else 'needs_inspection',report=summary))
    print('DONE',summary,flush=True)

if __name__=='__main__':
    with open('controller10.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:launch(sys.argv[1])
        except Exception:
            save('controller-error10.json',dict(time=time.time(),detail=traceback.format_exc()))
            raise
