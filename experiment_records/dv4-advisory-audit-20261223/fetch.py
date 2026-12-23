"""Read the frozen matched comparison only. No worker, scoring or model calls."""
import gzip, json, pathlib, subprocess, collections, re
P=pathlib.Path
paths=[]
for filename,batch in [('dv4-five25-20261219/latest-status.json','dv4-five25-20261219/five'),
                       ('dr-five25-20261219/snapshot.json','dr-five25-20261219/five'),
                       ('dv4-original-retry6-20261219/snapshot_recuris.json',None)]:
    for x in json.loads((P('..')/filename).read_bytes())['rows']:
        if x['arm'] in ('delta_v4','recuris'):
            paths.append([batch or (x['batch']+'/live'),x['job'],x['arm'],x['id'],x['source']])
assert len(paths)==100 and len(set(x[3] for x in paths))==50
assert all(len(set(x[3] for x in paths if x[2]==a))==50 for a in ['delta_v4','recuris'])
assert all(re.fullmatch('[a-z0-9-]+/(five|live)',b) and re.fullmatch('[a-f0-9]{20}',j) for b,j,*_ in paths)
r=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes','surf3-new',
                 'cd /mnt/data3/surf3 && python3 -B -'],input=('paths='+repr(paths)+'\n'+P('scan.py').read_text(encoding='utf-8')).encode(),capture_output=True)
if r.stderr:print(r.stderr.decode(errors='replace')[-1200:])
r.check_returncode()
lines=gzip.decompress(r.stdout).splitlines()
assert len(lines)>=100
print(len(lines),collections.Counter(json.loads(l)['batch'] for l in lines))
P('events.jsonl.gz').write_bytes(r.stdout)
