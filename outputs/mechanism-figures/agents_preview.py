from agents_collect import ROOT
import pypdfium2 as pdfium
from PIL import Image,ImageDraw,ImageChops
import json,re,sys
candidates=json.loads((ROOT/'candidates.json').read_text(encoding='utf8'))
chosen=[]
for c in candidates:
 if 'error' in c:continue
 if c['paper'] in ['communicativeagents','interleaved']:continue
 cap=c['caption'].lower()
 if c['number']>6:continue
 if re.search(r'^(figure|fig\.)\s*\d+[.:]?\s*(accuracy|performance|training|validation|visualization|visualisation|qualitative|quantitative|ablation|top-|detection results|comparison of accuracy)',cap):continue
 chosen.append(c)
print('Candidates',len(chosen))
(ROOT/'preview-candidates.json').write_text(json.dumps(chosen,indent=2),encoding='utf8')
for batch in range((len(chosen)+11)//12):
 sheet=Image.new('RGB',(1800,1800),'#ddd');draw=ImageDraw.Draw(sheet)
 for j,c in enumerate(chosen[batch*12:batch*12+12]):
  d=pdfium.PdfDocument(ROOT/(c['paper']+'.pdf'));im=d[c['page']-1].render(scale=2).to_pil().convert('RGB')
  w,h=im.size;pw,ph=c['size'];b=c['box'];im=im.crop((int(b[0]*w/pw),int(b[1]*h/ph),int(b[2]*w/pw),int(b[3]*h/ph)))
  im.save(ROOT/f"candidate-{c['id']:03d}.png")
  im.thumbnail((580,395));x=j%3*600;y=j//3*450
  sheet.paste(im,(x+10,y+25));draw.text((x+5,y+3),f"{c['id']} {c['paper']} p{c['page']} fig{c['number']}",fill='black')
  draw.text((x+5,y+424),c['caption'][:85].encode('ascii','replace').decode(),fill='black')
 sheet.save(ROOT/f'preview-{batch:02d}.jpg',quality=90)
 print('sheet',batch,flush=True)

