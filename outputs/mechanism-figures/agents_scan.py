from agents_collect import ROOT,PAPERS
import pdfplumber,pypdfium2 as pdfium
from PIL import Image,ImageDraw,ImageChops
import re,json,concurrent.futures
def scan(item):
 name,id=item
 try:
  out=[]
  with pdfplumber.open(ROOT/(name+'.pdf')) as pdf:
   title=pdf.pages[0].extract_text()[:180]
   for pi,p in enumerate(pdf.pages[:8]):
    words=p.extract_words(x_tolerance=2,y_tolerance=2)
    for wi,w in enumerate(words):
     if not re.match(r'^(Figure|Fig\.)$',w['text']):continue
     nxt=[v for v in words if abs(v['top']-w['top'])<4 and v['x0']>=w['x1']-1 and v['x0']<w['x1']+30]
     if not nxt or not re.match(r'^\d+[.:]?',nxt[0]['text']):continue
     # Actual captions begin near a column margin.
     if not (w['x0']<p.width*.23 or p.width*.47<w['x0']<p.width*.59):continue
     y=w['top'];right=w['x0']>p.width*.45
     xlo=p.width*.49 if right else 0
     xhi=p.width if right else p.width*.50
     objs=[o for typ in ['rect','curve','image','line'] for o in p.objects.get(typ,[]) if o.get('width',0)>2 and o.get('height',0)>2 and o['bottom']<y+2 and o['top']>max(35,y-500)]
     # Seed from nearest graphical objects within caption's own column.
     near=[o for o in objs if o['x1']>xlo+15 and o['x0']<xhi-15]
     if not near:continue
     bottom=max(o['bottom'] for o in near)
     if y-bottom>95:continue
     group=[o for o in near if o['bottom']>bottom-35]
     for _ in range(20):
      top=min(o['top'] for o in group)
      more=[o for o in objs if o['bottom']>=top-24 and o['top']<=bottom and (not right or o['x0']>p.width*.45)]
      if len(more)==len(group):break
      group=more
     bbox=[max(0,min(o['x0'] for o in group)-22),max(30,min(o['top'] for o in group)-22),min(p.width,max(o['x1'] for o in group)+22),y-4]
     if bbox[3]-bbox[1]<25:continue
     # Caption text, constrained to whichever region the illustration occupies.
     full=bbox[2]>p.width*.68 and bbox[0]<p.width*.30
     cx0=0 if full else (p.width*.49 if right else 0)
     cx1=p.width if full or right else p.width*.51
     cap=p.crop((cx0,max(0,y-1),cx1,min(p.height,y+85))).extract_text() or ''
     num=re.match(r'\d+',nxt[0]['text']).group()
     out.append(dict(paper=name,arxiv=id,page=pi+1,number=int(num),box=bbox,size=[p.width,p.height],caption=cap,title=title))
  return out
 except Exception as e:return [dict(error=name+':'+str(e))]
if __name__=='__main__':
 all=[]
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
  for out in ex.map(scan,PAPERS.items()):all.extend(out); print(out[0].get("paper", "empty") if out else "empty", len(out), flush=True)
 (ROOT/'candidates.json').write_text(json.dumps(all,indent=2),encoding='utf8')
 for n,c in enumerate(all):
  if 'error' in c:print(c);continue
  c['id']=n
  print(n,c['paper'],c['page'],c['number'],c['caption'][:115].encode('ascii','replace').decode())
 (ROOT/'candidates.json').write_text(json.dumps(all,indent=2),encoding='utf8')

