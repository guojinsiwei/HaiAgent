from agents_collect import ROOT
from PIL import Image,ImageDraw,ImageChops
import pypdfium2 as p
import json,zipfile,xml.etree.ElementTree as ET
out=ROOT/'render';d=p.PdfDocument(out/'review.pdf');assert len(d)==88,len(d)
stats=[]
for batch in range(8):
 sheet=Image.new('RGB',(1800,2000),'#bbb');dr=ImageDraw.Draw(sheet)
 for j,i in enumerate(range(batch*12,min(88,(batch+1)*12))):
  im=d[i].render(scale=1.6).to_pil().convert('RGB');im.save(out/f'page-{i+1:02d}.png')
  bb=ImageChops.difference(im,Image.new('RGB',im.size,'white')).getbbox();assert bb
  assert bb[0]>20 and bb[1]>20 and bb[2]<im.width-20 and bb[3]<im.height-20,(i,bb)
  stats.append(dict(page=i+1,size=im.size,ink_bbox=bb))
  im.thumbnail((585,450));x=j%3*600;y=j//3*500;sheet.paste(im,(x+5,y+25));dr.text((x+8,y+5),str(i+1),fill='black')
 sheet.save(out/f'review-{batch}.jpg',quality=90)
path=ROOT.parent/'智能体探索_多智能体_自进化机制图88幅.docx'
with zipfile.ZipFile(path) as z:
 tree=ET.fromstring(z.read('word/document.xml'));ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main','wp':'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'}
 texts=[t.text for t in tree.findall('.//w:t',ns) if t.text];pics=tree.findall('.//wp:inline',ns)
 assert not texts and len(pics)==88
(out/'verification.json').write_text(json.dumps(dict(pages=88,images=88,text_runs=0,page_checks=stats),indent=2))
print('Verified: 88 pages, 88 images, 0 text runs; all page content inside margins.')
