from check import *
def inspect(g,horizon):
 r=g['delta_v4']
 seq=window(g,horizon)['delta_v4']
 seen=set(); executed=[];blocked=Counter(); flipped=None; identical_next=0; nextaction=False; prior=[]; startrepeat=None
 for step,t,inp,status,o in r['ev']:
  if len(executed)==len(seq):break
  if '"executed":false' in o[:140]:
   row=json.loads(o[7:])
   blocked[row['reason']]+=1
   if row.get('advisoryNext') and not flipped:
    flipped=step;prior=[row.get('reason'),len(executed),inp.get('command')]
   continue
  y=unpack((step,t,inp,status,o))
  if not y:continue
  _,c,o=y
  executed.append((c,o))
  if flipped and not nextaction:
   identical_next=int(c==prior[2])
   nextaction=True
  if o.strip() not in ('','(no output)'):
   if (c,o) in seen and not startrepeat:startrepeat=len(executed)
   seen.add((c,o))
 assert executed==[(c,o)for _,c,o in seq]
 offset=prior[1] if flipped else len(seq)
 return [r['blind'],len(executed),flipped,offset,identical_next,len(executed)-offset, sum((c,o)in executed[:i] and o.strip() not in ('','(no output)')for i,(c,o) in enumerate(executed)if i>=offset),sum((c,o)in executed[:i] and o.strip() not in ('','(no output)')for i,(c,o) in enumerate(executed)if i<offset),dict(blocked)]
if __name__=='__main__':
 pairs,pre,rows=read()
 for b,d in cohorts(pairs).items():
  w=100 if b=='new' else 32
  groups=[inspect(g,w)for g in d.values()]
  if b=='new':
   for rec in groups:print(rec)
  print('advisory',b,sum(bool(x[2])for x in groups),[sum(x[j]for x in groups) for j in (1,3,4,5,6,7)])
