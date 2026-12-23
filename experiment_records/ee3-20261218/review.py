from cards import *
refuse=re.compile('^Error: (?:invalid justification|sandbox escalation)',re.I)
def rejected(a):return bool(refuse.match(a['out'] or ''))
def lab(t,ext='labels'):
 out={}
 for f in sorted(ROOT.glob(t+'*.'+ext+'.tsv')):
  for l in f.read_text(encoding='utf-8-sig').splitlines():
   if not l.strip():continue
   k,*v=l.split('\t')
   assert k not in out,(f,k)
   out[k]=v
 return out
def extra(tag,exclude=set()):
 for k,(b,p,r,reason) in lab(tag).items():
  if k in exclude:continue
  b,p,r=map(int,(b,p,r))
  if b<1 or r:continue
  d=read(ROOT/'blind'/tag/(k+'.json'))
  a=[v for v in d['steps'][b:] if not rejected(v)][:12]
  if not a or a[-1]['n']<=b+12:continue
  print(tag,k,b,p,r,reason)
  for x in a:
   if x['n']>b+12:print(x['n'],short(cmd(x),75),short(x['out'],110))
if __name__=='__main__':
 for tag in sys.argv[1:]:extra(tag)
