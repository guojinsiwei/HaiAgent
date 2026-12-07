"""Resume new claims after both methods have a real scored episode."""
import json,time,subprocess,sys
from pathlib import Path
from coordinator import R,C,D,main
while True:
    groups={}
    for m in ('agent-s3','zh-b'):
        scored=[]
        for p in (R/'dispatch'/m).glob('*/result.json'):
            try:
                j=json.loads(p.read_text())
                if j.get('score') in (0,1) and j.get('steps',0)>0 and (p.parent/'events.log').is_file():scored.append(j['task'])
            except (ValueError,OSError):continue
        groups[m]=scored
    if all(groups.values()):break
    time.sleep(12)
for host,root in [('surf3-new',D),('cubestudio_container2',C)]:
    cmd="python3 -c \"from pathlib import Path; p=Path('%s/DISPATCH-HOLD'); p.unlink(missing_ok=True)\"" % root
    while subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10',host,cmd]).returncode:time.sleep(20)
(R/'production-release.json').write_text(json.dumps(groups))
# Existing lanes drain all regular claims; robust second pass also covers the wildcard id.
while True:
    if all((R/'dispatch'/m/'shopping-challenge/claim.json').exists() for m in groups):break
    time.sleep(20)
sys.argv=['coordinator.py','production']
main()
