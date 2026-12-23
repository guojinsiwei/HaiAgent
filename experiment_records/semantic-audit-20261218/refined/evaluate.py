"""Score the 29-pair diagnostic pilot without changing the original audit."""
import csv,sys,json,hashlib
from math import comb
from collections import Counter
from prepare import R,lock,load,digest

def records(path,num):
 for line in (R/path).read_text(encoding='utf-8-sig').splitlines():
  if not line.strip():continue
  fields=line.split('\t')
  assert len(fields)==num,(path,fields)
  yield fields
def cue_labels():
 tags={}
 for p in ['cues_a.tsv','cues_b.tsv']:
  for k,d,s,u,z,tag,x,y in records(p,8):
   assert k not in tags and x and y,k
   d,s,u,z=map(int,(d,s,u,z))
   tags[k]=(d,s,u,z,tag,x,y)
 return tags
def validate():
 lock()
 follow=load('refined/follow.json')
 cues=cue_labels()
 blocks={k:(int(n),kind,msg) for k,n,kind,msg in records('blocks.tsv',4)}
 outcomes={k:(int(e),int(r),msg) for k,e,r,msg in records('responses.tsv',4)}
 assert set(cues)==set(blocks)==set(follow) and len(cues)==58
 assert {k for k,(b,_,_) in blocks.items() if b}==set(outcomes)
 results={}
 for k,rec in sorted(cues.items()):
  d,s,u,z,tag,x,y=rec
  b,kind,msg=blocks[k];e,r,comment=outcomes.get(k,(0,0,'无合格受阻事件'))
  n=len(follow[k])
  assert 0<=min(b,d,s,u,z,e,r)<=max(b,d,s,u,z,e,r)<=n,(k,rec)
  assert tag in {'kept','lost','missed','none','closed','unknown'},(k,tag)
  if tag=='none':assert (s,u,z)==(0,0,0),k
  if tag=='closed':assert s>0 and not u and not z,k
  if tag=='missed':assert s and not u,k
  if tag in {'kept','lost'}:assert 0<s<u<=z,k
  if tag=='lost':assert z>u,k
  for j in [u,z]:
   if j:assert s and 0<follow[k][str(s)]<=j,(k,s,j,follow[k][str(s)])
  for j in (e,r):
   if j:assert b and 0<follow[k][str(b)]<=j<=b+12,(k,b,e,r)
  if r:assert e and e<=r,k
  results[k]=dict(id=k,actions=n,discriminates=d,SC=int(d>0),SC12=int(0<d<=12),
                  setback=b,kind=kind,progress=e,recovered=r,EE=int(e>0) if b else None,
                  RR=int(r>0) if b else None,source=s,first_use=u,last_decision=z,retention=tag,
                  KR=int(tag=='kept') if tag in {'kept','lost','missed'} else None,
                  contrast_reason=x,constraint_reason=y,block_reason=msg,response_reason=comment)
 return results
def hist(group,metric):
 vals=[v[metric] for v in group if v[metric]!=None]
 return dict(hit=sum(vals),n=len(vals))
def paired(twins,metric):
 valid=[(a[metric],b[metric]) for a,b in twins if None not in (a[metric],b[metric])]
 more=sum(a>b for a,b in valid);less=sum(a<b for a,b in valid)
 p=min(1,2*sum(comb(more+less,i) for i in range(min(more,less)+1))/2**(more+less))
 return dict(n=len(valid),delta=sum(a for a,b in valid),recuris=sum(b for a,b in valid),
             win=more,tie=len(valid)-more-less,loss=less,sign_p=p)

def run():
 res=validate()
 print('Validated',len(res))
 if '--blinded' in sys.argv:return
 files=['design.json','blocks.tsv','responses.tsv','cues_a.tsv','cues_b.tsv']
 check={f:digest(R/f) for f in files}
 fp=R/'pilot-labels.json'
 if not fp.is_file():fp.write_text(json.dumps(check,indent=1),encoding='utf8')
 assert load('refined/pilot-labels.json')==check
 reg=load('tb2/mapping.json')
 grades={(s['task'],s['method']):s['score'] for s in load('tb2/manifest.json')}
 by={}
 for k,x in res.items():
  t=reg[k]['task'];m=reg[k]['method'];assert reg[k]['n']==x['actions']
  by[t,m]=dict(task=t,method=m,**x,official=grades[t,m])
 with (R/'pilot.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,list(next(iter(by.values()))))
  w.writeheader()
  w.writerows(by[k] for k in sorted(by))
 tt=sorted(set(t for t,m in by))
 assert len(tt)==29
 twins=[(by[t,'delta'],by[t,'recuris']) for t in tt]
 metrics=['SC','SC12','EE','RR','KR','official']
 summary={}
 for m in ('delta','recuris'):
  g=[by[t,m] for t in tt]
  summary[m]={k:hist(g,k) for k in metrics}
  summary[m]['setbacks']=dict(Counter(a['kind'] for a in g))
  summary[m]['cue_status']=dict(Counter(a['retention'] for a in g))
 summary['paired']={k:paired(twins,k) for k in metrics}
 for k in ['EE','KR']:
  summary['eligible_'+k]=[a['task'] for a,b in twins if None not in (a[k],b[k])]
 summary['same_broad_setback']=[a['task'] for a,b in twins if a['setback'] and b['setback'] and a['kind']==b['kind']]
 summary['opportunity_counts']={k:{'delta_only':sum(a[k]!=None and b[k]==None for a,b in twins),
     'recuris_only':sum(a[k]==None and b[k]!=None for a,b in twins),
     'neither':sum(a[k]==b[k]==None for a,b in twins)} for k in ('EE','KR')}
 (R/'results.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':run()
