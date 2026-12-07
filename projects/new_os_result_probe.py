from pathlib import Path
import json
b=Path('/mnt/data3/surf3/osworld-migration-20261112/home/osworld-v2-batch-20261111')
for camp in ['four-methods-20261112','adas-resume-1112']:
 for m in ['adas','aflow']:
  r=b/camp/m
  print('DIR',r,[(p.name,p.is_dir()) for p in r.glob('*')])
  for pattern in ['runs/*/evaluations/*/*/*/*/result.json','runs/*/evaluations/*/*/*/*/*/result.json','runs/*/evaluations/*/*/*/*/*/search-result.json']:
   ps=list(r.glob(pattern));print('PATTERN',pattern,len(ps))
   for p in ps[:1]:print('SAMPLE',p,p.read_text()[:2500])
p=Path('/mnt/data3/surf3/osworld-migration-20261112/deploy/local_dispatch.py')
ss=p.read_text().splitlines()
for i,s in enumerate(ss):
 if any(k in s for k in ['search-result','ADMISSION','effective','result.json','holds','unresolved']):print('CODE',i+1,'\n'.join(ss[max(0,i-1):i+3]))
