import subprocess,pathlib,gzip,sys,os
gym='--gym' in sys.argv
p=pathlib.Path('gym.jsonl.gz' if gym else 'receipts.jsonl.gz')
payload=(b'GYMONLY=True\n' if gym else b'')+pathlib.Path('survey.py').read_bytes()
with p.with_suffix('.part').open('wb') as f:
 subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes','research-host.invalid','cd /EXAMPLE_WORKSPACE/motivation-classics-20261220 && python3 -B -'],input=payload,stdout=f,check=True)
print(sum(1 for r in gzip.open(p.with_suffix('.part'))))
os.replace(p.with_suffix('.part'),p)
