from summary import *
pairs,_,rows=read()
lengths={g['delta_v4']['blind']:len(window(g,100)['delta_v4']) for g in cohorts(pairs)['new'].values()}
def switches(w):
 batches=defaultdict(list)
 prev={}
 index={}
 hits=Counter()
 for i in lengths:
  acts=rows[i]['ev']
  index[i]={z:j for j,z in enumerate([z for z,e in enumerate(acts) if unpack(e)],1)}
 for line in Path('switches.jsonl').read_text(encoding='utf-8').splitlines():
  ident,event,route,*extra=json.loads(line)
  if event=='switch':
   rev,kind,why=extra
   batches[ident].append(dict(blind=ident,issue=rows[ident]['task'],revision=rev,route=route,kind=kind,reason=why,act=[]))
   continue
  j=index[ident].get(extra[0])
  if not j or j>w[ident]:continue
  assert j>prev.get(ident,0)
  prev[ident]=j
  hits[ident]+=1
  if not batches[ident]:continue
  rec=batches[ident][-1]
  assert route==rec['route']
  rec['act'].append(j)
 data=[]
 for i,events in batches.items():
  s=rows[i]['actions']
  for e in events:
   assigned=e.pop('act')
   if not assigned:continue
   seen={(c,o)for _,c,o in s[:assigned[0]-1] if o.strip() not in ('','(no output)')}
   dup=[int(s[j-1][1:] in seen)for j in assigned]
   data.append(dict(**e,first=assigned[0],last=assigned[-1],actions=len(dup),same=dup[0],same3=int(all(dup[:3])) if len(dup)>=3 else '',same_all=int(all(dup))))
 print('events with action',len(data),len({e['blind']for e in data}),sum(hits.values()))
 for cat in ('all','valid','fallback'):
  t=[e for e in data if cat=='all' or (e['reason']=='invalid or rewritten semantic route')==(cat=='fallback')]
  print(cat,len(t),sum(e['same'] for e in t),sum(e['same3']==1 for e in t),sum(e['actions']>=3 for e in t),sum(e['same_all']for e in t))
 return data
if __name__=='__main__':
 data=switches(lengths)
 export('route_followup.csv',data)
 print('up to 200')
 switches({i:min(200,len(rows[i]['actions'])) for i in lengths})
