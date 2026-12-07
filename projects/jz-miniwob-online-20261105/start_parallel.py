"""One explicit concurrency handover: drain existing episodes, keep all runtime pins."""
from pathlib import Path
import hashlib,json,os,signal,subprocess,sys,time

ROOT=Path(__file__).resolve().parent
EXPECTED=Path('/data/share/lizh639/jz-live-validation-20261104/miniwob-online-20261105')


def process_table(script):
    result=[]
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():continue
        try:
            args=(proc/'cmdline').read_bytes().decode().split('\0')
            if script in args:
                i=args.index(script);result.append({'pid':int(proc.name),'mode':args[i+1],'arguments':args[i+2:]})
        except (OSError,UnicodeError):pass
    return result


def main():
    assert ROOT==EXPECTED
    sys.path.insert(0,str(ROOT/'runtime/ablation/online'))
    import run as native
    plan,manifest=native.load_plan(ROOT);native.check_stop(ROOT)
    assert not (ROOT/'parallel-handover.json').exists() and not (ROOT/'parallel-launch.json').exists()
    old_script=str(ROOT/'runtime/ablation/online/run.py')
    rows=process_table(old_script)
    managers=sorted([r for r in rows if r['mode'] in ('execute','arm')],key=lambda r:r['mode']!='execute')
    assert len(managers)==5,'four old arm managers and one supervisor required'
    for arm in manifest['arms']:
        a=ROOT/'arms'/arm;s=native.read(a/'status.json') if (a/'status.json').exists() else {}
        assert len(s.get('results',[]))<10 and not s.get('updates') and not any((a/'updates').glob('*'))
    suspended=[];started=False
    try:
        for row in managers:os.kill(row['pid'],signal.SIGSTOP);suspended.append(row['pid'])
        # Only dispatchers are paused. Model/GUI workers and their subprocesses keep running.
        time.sleep(.25)
        workers={}
        for row in process_table(old_script):
            if row['mode']=='worker':
                out=Path(row['arguments'][2]).resolve()
                assert out.is_relative_to(ROOT/'arms')
                workers[str(out)]=row['pid']
        audit={}
        for arm in manifest['arms']:
            a=ROOT/'arms'/arm;s=native.read(a/'status.json') if (a/'status.json').exists() else {'results':[],'updates':[]}
            assert len(s['results'])<10 and not s['updates'] and not any((a/'updates').glob('*'))
            current=native.cli(plan,'runtime-config','--registry',str(a/'registry'),'--mode','enforce')
            assert current['config']==native.read(a/'initial.json')['config']
            native.save(a/'status.before-parallel.json',s)
            audit[arm]={'completed':len(s['results']),'active_version':current['registry_version_id']}
        handover={'approved_by_user':True,'time':time.time(),'workers':workers,'suspended_managers':suspended,
            'old_script':old_script,'from_workers':4,'to_workers':8,'workers_per_arm':2,'batch_size':10,
            'arms':audit,'runtime_sha256':plan['runtime_sha256'],'shared_budget':plan['shared_budget'],
            'scheduler_sha256':hashlib.sha256((ROOT/'parallel_run.py').read_bytes()).hexdigest()}
        native.save(ROOT/'parallel-handover.json',handover)
        for kind in ('transport','controller'):
            directory=ROOT/'control'/kind
            for i in range(4,8):(directory/f'slot-{i}.lock').touch(exist_ok=False)
            native.save(directory/'settings.json',{'max_inflight':8})
        with (ROOT/'parallel.log').open('x') as log:
            p=subprocess.Popen([plan['python'],'/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py',
                plan['python'],str(ROOT/'parallel_run.py'),str(ROOT)],cwd=ROOT,env=native.env_settings(plan),
                stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        started=True
        native.save(ROOT/'parallel-start-process.json',{'pid':p.pid,'started':time.time(),'workers':8})
        status=native.read(ROOT/'STATUS.json');status.update(status='running',workers=8,episode_workers_per_arm=2,
            active_scheduler_pid=p.pid,concurrency_handover=handover)
        native.save(ROOT/'STATUS.json',status)
        print(json.dumps({'pid':p.pid,'workers':8,'adopted_live_workers':len(workers),'arms':audit}))
    except BaseException:
        if not started:
            for kind in ('transport','controller'):native.save(ROOT/'control'/kind/'settings.json',{'max_inflight':4})
            for pid in suspended:
                try:os.kill(pid,signal.SIGCONT)
                except ProcessLookupError:pass
            if (ROOT/'parallel-handover.json').exists():
                (ROOT/'parallel-handover.json').rename(ROOT/'parallel-handover-failed-before-launch.json')
        raise


if __name__=='__main__':main()
