from pathlib import Path as P
import sys,os,json,hashlib,importlib,subprocess,collections
D=P(__file__).resolve().parent
H=D.parent/'dr-five25-20261219'
sys.path.insert(0,str(H))
import environment as e
L=e.L
read=e.read
sha=e.sha
def tasks():
 rows={}
 for f in sorted((L/'plans').glob('*.json')):
  z=read(f)
  assert all(sha(P(p))==v for p,v in z['proof'].items())
  for row in z['rows']:
   jobs=[c for c in z['jobs'] if c['row']==row]
   assert len(jobs)==2
   for c in jobs:
    d=L/'runs'/c['job']
    x=read(d/'outcome.json')
    assert x['status']=='scored' and x['score'] in [0,1] and x['task']==row['id']
    assert all(v['requested']==v['returned']=='gpt-6.2-sol' and v['endpoint']=='https://relay.example.invalid/v1/responses' for v in x['versions'])
   rows[row['id']]=row
 assert len(rows)==25
 return rows
