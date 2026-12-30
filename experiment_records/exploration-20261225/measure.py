"""Count only completed external actions, never role messages. See README for limitations."""
from blind import load,triples,clip
import collections as co, re,csv,json,statistics as stats
from pathlib import Path as P
A=['delta_v4','rb','high']
REF={
'7324':r'test_mark|test_collection|mark_expression|markexpression',
'7080':r'unittest_(?:lint|expand_modules)|test_self|ignore.path|recursive.ignore|expand_modules',
'4687':r'test_computation|test_dataarray|test_dataset|where',
'7229':r'test_computation|test_dataarray|test_dataset|where',
'6599':r'test_computation|polyval|polyfit',
'5840':r'test_conftest|test_pluginmanager|test_config|conftest|test_collection',
'7205':r'test_setuponly|setup_show|setuponly',
'4970':r'test_similar|symilar|similarit|test_checkers',
'4661':r'unittest_lint|test_config|test_self|pylint_home|pylint.*home|pylint.*xdg',
'20438':r'test_sets|sets/tests|test_contains|test_fancysets|test_productset|test_conditionset',
}
prod=re.compile(r'(?:^|/)(?:xarray/core|src/_pytest|pylint/(?:lint|config|checkers|utils)|sympy/sets)/(?!(?:.*/)?tests/)[\w./-]+\.py$')
test=re.compile(r'(?:^|/)(?:tests?|testing)/|(?:^|/)(?:unit)?test_\w+\.py')
def change(tool,i,out):
 if tool in ('write','edit'):
  f=i.get('file_path','')
  if 'successfully' in out or 'Wrote file' in out or 'created' in out:
   return 'prod' if prod.search(f) and not test.search(f) else ('test' if test.search(f) else '')
 if tool=='bash':
  c=i.get('command','')
  if re.search(r'(?m)Traceback \(most recent call last\)|SyntaxError:|^\[exit code: [1-9]',out):return ''
  if not re.search(r'\.write_text\(|open\(.{0,75},\s*["\x27][wa]["\x27]|sed\s+-[\w]*i\b|apply_patch|(?:^|\s)>>?\s*[\w./-]+\.py',c):return ''
  files=re.findall(r'[\w./-]+\.py\b',c)
  if any(test.search(f) for f in files):return 'test'
  if any(prod.search(f)for f in files):return 'prod'
 return ''
def testrun(t,c,o):
 if not re.search(r'\b(?:py\.?test|sympy\.test|bin/test)\b',c) or not re.search(REF[t],c,re.I):return None
 if not re.search(r'\b\d+ (?:failed|passed|exceptions?)\b',o):return None
 if re.search(r'(?i)\b[1-9]\d* (?:failed|exceptions?|errors?)\b|ERROR collecting|INTERNALERROR|^FAILED ',o,re.M):return 'red'
 if re.search(r'\b[1-9]\d* passed\b',o):return 'green'
def metrics(act,t):
 counts=co.Counter()
 prev=set();seen=set();last={};dups=0;edit=0;clean_red=False;last_test_edit=0;last_edit=0
 for j,(tool,i,s,o,h) in enumerate(act,1):
  c=i.get('command','')
  if o and not o.startswith('(no output') and tool not in ('edit','write'):
   if h in seen:dups+=1
   seen.add(h)
  kind=change(tool,i,o)
  if kind=='test':last_test_edit=j
  if kind=='prod':
   edit=edit or j;last_edit=j
  if tool!='bash':continue
  result=testrun(t,c,o)
  if not result:continue
  counts['tested']=1
  if edit and j>edit:counts['retest']=1
  if result=='red':
   counts['red']=1
   last[c.strip()]=j
  if result=='green' and last_edit and last_edit<j:
   counts['green']=1
   if c.strip() in last and last_test_edit<last[c.strip()]<last_edit:
    counts['redgreen']=1
 counts.update({'actions':len(act),'repeat':dups,'edited':int(bool(edit))})
 return counts
def main():
 rs,seeds,timestamp=load();pairs=triples(rs)
 labs={}
 for f in sorted(P('.').glob('labels_*.tsv')):
  for line in f.read_text(encoding='utf-8-sig').splitlines():
   if not line.strip():continue
   uid,k,why=line.split('\t',2)
   assert uid not in labs and 0<=int(k)<=12
   labs[uid]=int(k),why
 ref={(z['task'],int(z['n'])):z for z in csv.DictReader(open('../swe-verified-r2-extra5-20261224/paired-100.csv'))}
 rows=[]
 for (task,n),g in sorted(pairs.items()):
  if g['rb']['group']=='gym':continue
  w=min(len(z['actions']) for z in g.values());q=min(w,12)
  assert len(set(v['k'] for v in g.values()))==1
  retry=any(v['attempt']>1 for v in g.values())
  for a in A:
   z=g[a];uid=z['blind'];acts=z['actions'];t=task.split('-')[-1]
   assert int(ref[task,n][a])==z['score']
   k,why=labs.get(uid,(-1,''))
   assert k<1 or (k<=len(acts) and acts[k-1][0]=='bash'),(uid,k)
   row=dict(task=task,n=n,arm=a,uid=uid,batch='extra' if z['group']=='extra' else 'original',attempt=z['attempt'],any_retry=int(retry),official=z['score'],window12=q,window50=min(w,50),window100=min(100,w),first=k,
       early=int(0<k<=q),unmatched=int(k>0),reason=why,path=z['audit_path'])
   for label,window in [('12',12),('25',min(25,w)),('50',min(50,w)),('100',min(100,w)),('all',len(acts))]:
    cnt=metrics(acts[:window],t)
    for m in ('actions','edited','tested','red','green','redgreen','retest','repeat'):row[m+label]=cnt[m]
   rows.append(row)
 assert len(rows)==3*97
 with open('verified.csv','w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
 print('labeled',sum(x['first']>=0 for x in rows),'missing',sum(x['first']<0 for x in rows))
 metrics1='early unmatched edited50 retest25 retest50 retest100 retestall green50 greenall redgreen100 redgreenall repeat50 actions50 repeatall actionsall official'.split()
 print('metrics',*metrics1)
 for name,sel in [('all',rows),('old',[z for z in rows if z['batch']=='original']),('new',[z for z in rows if z['batch']=='extra']),('first-only',[z for z in rows if not z['any_retry']]),('12full',[z for z in rows if z['window12']==12])]:
  print(name,len(sel)//3)
  for a in A:
   group=[z for z in sel if z['arm']==a];print(a,*[sum(x[k] for x in group)for k in metrics1])
 if len(labs)==291:
  for k in ['early','retest50','retestall','redgreenall']:
   print(k,[(task.split('-')[-1],[sum(x[k] for x in rows if x['task']==task and x['arm']==a) for a in A])for task in sorted({x['task']for x in rows})])
if __name__=='__main__':main()
