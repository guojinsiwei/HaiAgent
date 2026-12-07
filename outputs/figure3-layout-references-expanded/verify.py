from pathlib import Path
import pypdfium2 as p
from PIL import Image,ImageDraw,ImageChops
import json,zipfile,xml.etree.ElementTree as ET
r=Path(__file__).resolve().parent;o=r/'render';pdf=p.PdfDocument(o/'review.pdf');assert len(pdf)==102,len(pdf)
stats=[]
for batch in range(9):
 sh=Image.new('RGB',(1800,1800),'#ddd');dr=ImageDraw.Draw(sh)
 for j,i in enumerate(range(batch*12,min(102,batch*12+12))):
  im=pdf[i].render(scale=1.5).to_pil().convert('RGB');im.save(o/f'page-{i+1:03d}.png')
  bb=ImageChops.difference(im,Image.new('RGB',im.size,'white')).getbbox()
  assert bb and bb[0]>30 and bb[1]>30 and bb[2]<im.width-30 and bb[3]<im.height-30,(i,bb)
  stats.append({'page':i+1,'ink_bbox':bb});im.thumbnail((580,410));x=j%3*600;y=j//3*450;sh.paste(im,(x+10,y+25));dr.text((x+10,y+5),str(i+1),fill='black')
 sh.save(o/f'review-{batch}.jpg',quality=90)
 print('review',batch,flush=True)
with zipfile.ZipFile(next(r.glob('*.docx'))) as z:
 xml=ET.fromstring(z.read('word/document.xml'))
 assert len(xml.findall('.//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'))==0
 assert len(xml.findall('.//{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}inline'))==102
(o/'verification.json').write_text(json.dumps({'pages':102,'images':102,'added_text':0,'checks':stats},indent=2),encoding='utf-8')
print('PASS 102 pages; 102 images; no added text; no page overflow.')
