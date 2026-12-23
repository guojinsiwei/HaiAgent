"""Check positional constraints before joining treatments."""
from pathlib import Path
from collections import Counter
import json, hashlib, sys
from blind import windows
H=Path(__file__).resolve().parent
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def load(file):return json.loads((H/file).read_bytes())
def labels(files,prefix=''):
 results={}
 for f in files:
  for l in f.read_text(encoding='utf-8-sig').splitlines():
   if not l.strip():continue
   key,dirs,events,note=l.split('\t')
   assert key not in results,key
   row=load(prefix+'blind/'+key+'.json')
   n=len(row['steps'])
   assert [s[0] for s in row['steps']]==list(range(1,n+1))
   assert [list(w) for w in windows(n)]==row['windows'],key
   d=list(map(int,dirs.split(',')))
   assert len(d)==3 and all(0<=i<=n for i in d),(key,d,n)
   w=[list(map(int,tri.split(','))) for tri in events.split()]
   assert len(w)==len(row['windows']) and w and note,(key,w,row['windows'])
   for (a,b),(e,s,u) in zip(row['windows'],w):
    assert e in (-1,0) or a<=e<=b,(key,e,a,b)
    assert (not s and not u) or (a<=s<=min(n-1,b) and (not u or s<u<=min(n,s+12))),(key,s,u,a,b,n)
   results[key]=dict(key=key,task=row['task'],n=n,d=d,w=w,windows=row['windows'],note=note)
 return results
def validate(freeze=False):
 files=sorted(H.glob('labels_*.tsv'))
 data=labels(files)
 expected={f.stem for f in (H/'blind').glob('*.json') if f.stem[0] in 'TL' or f.stem[:3] in ('X11','X17','X18')}
 assert data.keys()==expected,expected.symmetric_difference(data)
 assert Counter(k[0] for k in data)=={'T':58,'L':80,'X':3}
 assert len(set(r['task'] for r in data.values()))==49
 files+=[H/'codebook.md',H/'tb2/rubric.json',H/'longcli/rubric.json',H/'blind.py',*sorted((H/'blind').glob('*.json'))]
 lock={str(f.relative_to(H).as_posix()):digest(f) for f in files}
 if freeze:
  with (H/'annotation-lock.json').open('x') as f:json.dump(lock,f,indent=1)
 else:assert lock==load('annotation-lock.json')
 return data
if __name__=='__main__':
 x=validate('--freeze' in sys.argv)
 print(len(x),'traces;',sum(v['n'] for v in x.values()),'steps;',sum(len(v['w']) for v in x.values()),'windows')
