from pathlib import Path
import sys,json,concurrent.futures
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'mechanism-figures'))
import agents_scan
agents_scan.ROOT=ROOT
from PIL import Image,ImageDraw
import pypdfium2 as pdfium
papers=json.loads((ROOT/'papers.json').read_text(encoding='utf-8'))
out=[]
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
 for rs in ex.map(agents_scan.scan,[(n,i) for n,i in papers.items() if (ROOT/(n+'.pdf')).exists()]):out.extend(rs)
cs=[c for c in out if 'error' not in c]
for i,c in enumerate(cs):c['id']=i
(ROOT/'candidates.json').write_text(json.dumps(cs,indent=2),encoding='utf-8')
for b in range((len(cs)+11)//12):
 sheet=Image.new('RGB',(1800,1800),'#ddd');draw=ImageDraw.Draw(sheet)
 for j,c in enumerate(cs[b*12:b*12+12]):
  d=pdfium.PdfDocument(ROOT/(c['paper']+'.pdf'));im=d[c['page']-1].render(scale=2).to_pil().convert('RGB')
  im=im.crop(tuple(round(v*2) for v in c['box']));im.save(ROOT/f"candidate-{c['id']:03d}.png")
  im.thumbnail((580,405));x=j%3*600;y=j//3*450;sheet.paste(im,(x+10,y+25));draw.text((x+5,y+3),f"{c['id']} {c['paper']} p{c['page']} fig{c['number']}",fill='black')
  draw.text((x+5,y+430),c['caption'][:75].encode('ascii','replace').decode(),fill='black');d.close()
 sheet.save(ROOT/f'contact-{b:02d}.jpg',quality=90)
 print('contact',b,flush=True)
print('count',len(cs),flush=True)
