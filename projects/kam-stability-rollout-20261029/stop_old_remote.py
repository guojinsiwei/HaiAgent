"""Stop only the two explicitly identified KaM queues and their owned job groups."""
from pathlib import Path
import json,os,signal,time
P=Path('/data/share/lizh639')
N=P/'kam-stability-rollout-20261029'
ROOTS=[P/'kam-matched100-20261029',P/'kam-repair-run-20261029']
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def save(p,v):
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_suffix('.stop.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
def identity(pid):
    try:
        s=Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split()
        return int(s[19]) if s[0] not in ('Z','X') else None
    except (OSError,ValueError):return None
def owned(row,root):
    pid=row.get('pid')
    if not pid or identity(pid)!=row.get('start_ticks'):return False
    command=Path('/proc',str(pid),'cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace')
    assert str(root)+'/' in command,('process ownership mismatch',pid)
    assert os.getpgid(pid)==pid,('unexpected process group',pid)
    return True
N.mkdir(exist_ok=True)
receipt_path=N/'history/stop-old.json'
assert not receipt_path.exists(),'Stop already recorded: inspect before repeating'
receipt={'time':time.time(),'roots':{},'budget_reset':False,'prior_results_preserved':True}
# Stop scheduling before taking the stable worker inventory.
for root in ROOTS:
    (root/'STOP').write_text('User requested upgrade to KaM stability candidate.\n')
    row=read(root/'dispatch-process.json')
    save(N/'history'/(root.name+'-queue-before.json'),read(root/'queue-state.json'))
    if owned(row,root):os.kill(row['pid'],signal.SIGTERM)
    receipt['roots'][root.name]={'dispatcher':row,'jobs':[]}
time.sleep(1)
for root in ROOTS:
    row=read(root/'dispatch-process.json')
    if owned(row,root):os.kill(row['pid'],signal.SIGKILL)
    state=read(root/'queue-state.json')
    for key,row in state.get('rows',{}).items():
        if row.get('stage')=='running' and owned(row,root):
            receipt['roots'][root.name]['jobs'].append({'job':key,**row})
            os.killpg(row['pid'],signal.SIGTERM)
save(receipt_path,receipt)
time.sleep(8)
for root in ROOTS:
    for row in receipt['roots'][root.name]['jobs']:
        if owned(row,root):os.killpg(row['pid'],signal.SIGKILL)
time.sleep(1)
for root in ROOTS:
    state=read(root/'queue-state.json')
    stopped={r['job']:r for r in receipt['roots'][root.name]['jobs']}
    for key,row in state.get('rows',{}).items():
        if key in stopped:
            assert identity(row['pid'])!=row['start_ticks']
            row.update(stage='interrupted_by_upgrade',interrupted_at=time.time())
    save(root/'queue-state.json',state)
    receipt['roots'][root.name]['stopped_jobs']=len(stopped)
receipt['completed_at']=time.time();save(receipt_path,receipt)
print(json.dumps({'stopped':{k:v['stopped_jobs'] for k,v in receipt['roots'].items()},'receipt':str(receipt_path)}))
