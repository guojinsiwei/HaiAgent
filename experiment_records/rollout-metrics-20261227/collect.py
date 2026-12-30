"""Run on the workstation. Export only score receipts and deterministic, de-identified features."""
import csv, gzip, json, pathlib, subprocess, sys, os, base64
P = pathlib.Path
HERE = P(__file__).resolve().parent
REMOTE = '/EXAMPLE_WORKSPACE/motivation-classics-20261220'
def table(name):
    with (HERE.parent / name).open(encoding='utf-8-sig', newline='') as f:
        yield from csv.DictReader(f)
swe = [[r['task'],int(r['n']),r['arm'],int(r['official']),r['path']]
       for r in table('exploration-20261225/verified.csv')]
other = [[r['task'],int(r['repeat']),r['arm'],int(r['score'])]
         for r in table('fork-audit-1225/paired.csv')]
assert len(swe)==291 and len(other)==147
assert all(a in ('rb','delta_v4','high') for _,_,a,*_ in swe+other)
code = (HERE/'extract.py').read_bytes()
payload = b"TABLES="+repr([swe,other]).encode('ascii')+b"\n"+code
r = subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes',
                    'research-host.invalid','cd '+REMOTE+' && python3 -B -'],input=payload,stdout=subprocess.PIPE,check=True)
raw=gzip.decompress(r.stdout)
data=json.loads(raw)
rows=data['rows']
print(len(rows),'scored branches from',len(set(x['task'] for x in rows)),'checkpoints')
dest=HERE/'features.json.gz'
tmp=dest.with_suffix('.tmp')
tmp.write_bytes(gzip.compress(raw,mtime=0))
os.replace(tmp,dest)
