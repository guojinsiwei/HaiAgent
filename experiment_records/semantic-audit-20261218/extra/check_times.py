from collect_longcli import PROGRAM,OUT
import json,subprocess
script=PROGRAM.split('    entries={}')[0]+"""
    if not ok:continue
    print(task)
    print({k:list(v.keys()) for k,v in {e['event']:e for e in events(klog)}.items() if 'tool' in k or 'request' in k})
    print({k:list(v.keys()) for k,v in {e['event']:e for e in events(a/'provider-events.jsonl')}.items() if k=='request'})
    break
"""
ssh=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','-J','jumpServer','surf3-new','python3 -B -']
print(subprocess.run(ssh,input=script.encode(),stdout=subprocess.PIPE,timeout=90,check=True).stdout.decode())
