"""User-authorized three-arm invalidation; retain control evaluation and all artifacts."""
from pathlib import Path
import json,os,signal,subprocess,sys,time

ROOT=Path('/data/share/lizh639/jz-live-validation-20261104/miniwob-online-20261105')
INVALID=('full','without_local','without_task')

def save(path,value):
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2));tmp.replace(path)

def processes():
    rows={}
    for line in subprocess.check_output(['ps','-eo','pid=,ppid=,stat=,args='],text=True).splitlines():
        bits=line.strip().split(None,3)
        if len(bits)==4:rows[int(bits[0])]={'parent':int(bits[1]),'state':bits[2],'args':bits[3]}
    return rows

def main():
    record=ROOT/'restart-invalidation-20261106.json'
    if record.exists():raise RuntimeError('handover record already exists; inspect before rerunning')
    launch=json.loads((ROOT/'resume-launch.json').read_text());pid=launch['pid'];ps=processes()
    if pid not in ps or 'resume_300.py' not in ps[pid]['args'] or str(ROOT) not in ps[pid]['args']:
        raise RuntimeError('scheduler identity differs')
    if (ROOT/'USER-STOP.json').exists() or (ROOT/'STOP-REQUEST.json').exists():raise RuntimeError('user stop')
    os.kill(pid,signal.SIGSTOP)
    ps=processes();stop={i for i,p in ps.items() if any(str(ROOT/'arms'/a)+'/' in p['args'] for a in INVALID)}
    while True:
        expanded=stop|{i for i,p in ps.items() if p['parent'] in stop}
        if expanded==stop:break
        stop=expanded
    keep={i:p for i,p in ps.items() if str(ROOT/'arms/without_collaboration')+'/' in p['args']}
    if stop.intersection(keep):raise RuntimeError('control arm intersects stop set')
    snapshots={a:json.loads((ROOT/'arms'/a/'status.json').read_text()) for a in INVALID}
    value={'time':time.time(),'reason':'User invalidated three old arms and requested corrected ablation',
        'invalidated_arms':list(INVALID),'kept_arm':'without_collaboration','scheduler_pid':pid,
        'terminated_pids':sorted(stop),'retained_processes':keep,'prior_statuses':snapshots,
        'scores_and_logs_preserved':True,'ledger_untouched':True,'stage':'stopping'}
    save(record,value)
    os.kill(pid,signal.SIGKILL)
    for i in stop:
        try:os.kill(i,signal.SIGTERM)
        except ProcessLookupError:pass
    time.sleep(2)
    current=processes()
    for i in stop:
        if i in current and current[i]['args']==ps[i]['args'] and not current[i]['state'].startswith('Z'):
            try:os.kill(i,signal.SIGKILL)
            except ProcessLookupError:pass
    for a in INVALID:
        state=snapshots[a];state.update(status='invalidated',excluded_from_ablation=True,
            invalidation_reason=value['reason'],invalidated_at=value['time'])
        save(ROOT/'arms'/a/'status.json',state)
    value['stage']='invalidated';save(record,value)
    print(json.dumps({k:value[k] for k in ['stage','invalidated_arms','kept_arm','terminated_pids','retained_processes']}))

if __name__=='__main__':main()
