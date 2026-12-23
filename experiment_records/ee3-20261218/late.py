from review import *
def late():
 for tag in ('pilot','tb','swe'):
  for k,v in sorted(lab(tag).items()):
   b,p,r=map(int,v[:3])
   if b<=0 or p:continue
   a=read(ROOT/'blind'/tag/(k+'.json'))['steps']
   z=[x for x in a[b:] if not rejected(x)]
   yield k,v,z
if __name__=='__main__':
 for i,(k,v,z) in enumerate(late()):
    if len(sys.argv)>1 and str(i) not in sys.argv[1:]:continue
    print(i,k,v[-1][:32])
    for j,x in enumerate(z[12:24],13):
        s=cmd(x).replace('cd /testbed && ','').replace('/opt/miniconda3/envs/testbed/bin/','')
        if s.startswith(('read {','grep {','glob {','list {')):continue
        print(str(j)+'/'+str(x['n']),short(s,55),short(x['out'],55))
