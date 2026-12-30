"""Read only the designated SWE-Gym audit records on example-host."""
import subprocess,pathlib,gzip,json,os
p=pathlib.Path('events.jsonl.gz')
payload=pathlib.Path('route_extract.py').read_bytes()
with p.with_suffix('.part').open('wb') as f:
 subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes','research-host.invalid','cd /EXAMPLE_WORKSPACE/motivation-classics-20261220/gym-fork20-20261225 && /EXAMPLE_WORKSPACE/delta-r9-20261216/venv/bin/python -B -'],input=payload,stdout=f,check=True)
print(sum(1 for r in gzip.open(p.with_suffix('.part'))))
os.replace(p.with_suffix('.part'),p)
