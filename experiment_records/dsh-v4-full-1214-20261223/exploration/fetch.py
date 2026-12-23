import subprocess,pathlib,os,gzip
p=pathlib.Path('events.jsonl.gz')
with p.with_suffix('.part').open('wb') as f:
 subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes','surf3-new','cd /mnt/data3/surf3/motivation-classics-20261220/dsh-v4-full-1214-20261223 && python3 -B -'],input=pathlib.Path('extract.py').read_bytes(),stdout=f,check=True)
print(sum(1 for row in gzip.open(p.with_suffix('.part'))))
os.replace(p.with_suffix('.part'),p)
