"""Owned dispatch-only holds; running workers are never interrupted."""
import argparse,json,os,subprocess,time
from pathlib import Path
R=Path(__file__).resolve().parent
B=R.parent/'opencua-baseline-516-20261026'
M=R.parent/'gui-methods-3x80-20261026'/'opencua-r1'
TARGETS=[(B/'repair2/STOP',B/'repair2/dispatch.py'),(M/'STOP',M/'dispatch.py')]
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def processes(script):
    rows=[]
    for p in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            cmd=[x.decode() for x in p.read_bytes().split(b'\0') if x]
            if str(script) not in cmd:continue
            env={}
            for item in (p.parent/'environ').read_bytes().split(b'\0'):
                key,_,value=item.partition(b'=')
                if key.decode(errors='replace') in {'CUDA_VISIBLE_DEVICES','NVIDIA_VISIBLE_DEVICES','PYTHONPATH','OPENBLAS_NUM_THREADS','OMP_NUM_THREADS'}:env[key.decode()]=value.decode()
            rows.append(dict(pid=int(p.parent.name),command=cmd,cwd=str((p.parent/'cwd').resolve()),environment=env))
        except (OSError,UnicodeError):pass
    return rows
def acquire():
    record=read(R/'priority-holds.json')
    if record and not record.get('released'):
        # Infrastructure handoffs may restart the old dispatcher and consume STOP.
        # Reassert only our owned missing markers; retain any foreign replacement.
        for row in record['holds']:
            if not row['owned']:continue
            marker=Path(row['marker'])
            try:
                with marker.open('x') as f:json.dump(dict(owner=str(R),reason='User highest priority SUZ 3x50',time=time.time()),f)
                row['reasserted_at']=time.time()
            except FileExistsError:pass
        (R/'priority-holds.json').write_text(json.dumps(record,indent=2))
        return record
    rows=[]
    for marker,script in TARGETS:
        owned=False
        try:
            with marker.open('x') as f:json.dump(dict(owner=str(R),reason='User highest priority SUZ 3x50',time=time.time()),f)
            owned=True
        except FileExistsError:pass
        rows.append(dict(marker=str(marker),script=str(script),owned=owned,processes=processes(script)))
    record=dict(created=time.time(),owner=str(R),released=False,holds=rows)
    (R/'priority-holds.json').write_text(json.dumps(record,indent=2));return record
def release():
    record=read(R/'priority-holds.json')
    if not record or record.get('released'):return record
    for row in record['holds']:
        marker=Path(row['marker']);script=Path(row['script'])
        if not row['owned'] or read(marker).get('owner')!=str(R):continue
        marker.unlink()
        if not processes(script) and row['processes']:
            old=row['processes'][0]
            with (R/('resume-'+script.parent.name+'.log')).open('a') as f:
                p=subprocess.Popen(old['command'],cwd=old['cwd'],env=dict(os.environ,**old['environment']),stdout=f,stderr=f,start_new_session=True)
            row['resumed_pid']=p.pid
    record.update(released=True,released_at=time.time());(R/'priority-holds.json').write_text(json.dumps(record,indent=2));return record
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['acquire','release']);a=p.parse_args()
    print(json.dumps(acquire() if a.action=='acquire' else release(),indent=2))
