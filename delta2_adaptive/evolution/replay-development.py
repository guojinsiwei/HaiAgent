"""Read only registered historical development traces and replay locally without an API."""
from pathlib import Path
import subprocess
import sys
import json

here=Path(__file__).resolve().parent
mode=sys.argv[1]
scripts={'fork':('fork-inputs.py','fork-selection.mjs'),'v4':('fork-inputs.py','fork-selection.mjs'),
         'exposure':('exposure-inputs.py','exposure-replay.mjs'),
         'history':('../verification/timing-replay-export.py','history-exposure.mjs')}
source,analysis=scripts[mode]
command=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12',
         '-J','jumpServer','surf3-new','python3 -B -']
script=(here/source).read_bytes()
if mode=='v4':
    command[-1]+=' --prefixes'
if mode=='exposure':
    script=(here.parent/'verification/route-audit-source.py').read_bytes()+b'\n'+script
if mode=='history':
    archives=sorted({row['campaign'] for name in ('timing-replay-result.json','timing-replay-additional.json')
                     for row in json.loads((here.parent/'verification'/name).read_bytes())['tasks']})
    assert all(s.startswith('tb2-') and s.replace('-','').isalnum() for s in archives)
    command[-1]+=' --routes '+' '.join('/mnt/data3/surf3/'+s for s in archives)
    script=(here.parent/'verification/route-audit-source.py').read_bytes()+b'\n'+script
raw=subprocess.run(command,input=script,stdout=subprocess.PIPE,check=True)
flags=['--independent'] if mode=='v4' else []
subprocess.run(['node',here/analysis,*flags,Path(sys.argv[2]).resolve()],input=raw.stdout,check=True)
