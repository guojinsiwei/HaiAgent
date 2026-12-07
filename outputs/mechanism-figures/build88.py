from expand_collect import ROOT,PAPERS
from pathlib import Path
import json,hashlib
import pypdfium2 as pdfium
from PIL import Image,ImageChops,ImageDraw
from docx import Document
from docx.shared import Inches,Pt
BASE=ROOT.parent
IDS=[1,4,7,11,13,14,15,19,21,24,38,39,45,46,47,50,51,52,56,67,70,73,77,79,80,81,85,86,88,90,91,93,98,100,104,105,106,107,109,115,116,121,122,123,126,131,137,141,146,149,150,154,163,164,165,173,174,176,179,182,183,188,192,193,196,206,208,211,212,213,215,216,220,231,252,255,256,258,259,264]
cs={c['id']:c for c in json.loads((ROOT/'candidates.json').read_text()) if 'id'in c}
# Explicit crops reviewed against original paper pages.
manual={
1:('resnet',2,(.15,.095,.395,.197)),
13:('inceptionv3',4,(.18,.12,.355,.312)),
15:('inceptionv3',4,(.10,.412,.465,.635)),
19:('bam',5,(.060,.045,.955,.252)),
21:('inceptionv4',4,(.075,.105,.465,.288)),
24:('inceptionv4',4,(.08,.345,.465,.588)),
38:('mobilenet',3,(.515,.095,.90,.482)),
46:('mobilenetv2',3,(.115,.262,.480,.468)),
47:('sknet',3,(.08,.09,.90,.250)),
70:('coordatt',3,(.10,.09,.91,.292)),
93:('fca',4,(.11,.09,.87,.525)),
106:('deformconv',3,(.10,.085,.465,.255)),
146:('fpn',3,(.57,.085,.825,.245)),
149:('panet',3,(.15,.085,.405,.198)),
176:('cswin',4,(.09,.090,.885,.157)),
193:('nat',2,(.505,.09,.90,.286)),
258:('mamba',8,(.15,.085,.88,.310)),
}
# Additional tight crops within candidates remove adjacent columns and captions.
sub={11:(0,0,.46,1),52:(0,.14,1,1),79:(.02,.08,.975,.99),80:(.02,.14,.95,1),81:(.07,.15,1,1),
104:(0,0,.54,1),105:(.15,0,1,1),109:(.09,0,1,1),121:(0,.12,1,1),131:(.07,0,1,1),137:(0,.09,1,1),
164:(0,0,.46,.91),174:(.02,0,1,1),179:(.06,0,1,1),188:(.04,0,1,1),192:(.02,0,1,1),196:(0,.07,1,1),
220:(0,.10,1,1),231:(.02,.08,1,1),252:(0,0,.94,1),256:(.015,0,1,1),264:(0,.07,.59,1)}
records=[]
for i in range(1,9):
 records.append(dict(path=str(BASE/f'figure-{i:02d}.png'),source=json.loads((BASE/'sources.json').read_text())[i-1]))
for id in IDS:
 c=cs[id];n=c['paper'];page=c['page'];pw,ph=c['size'];b=[c['box'][0]/pw,c['box'][1]/ph,c['box'][2]/pw,c['box'][3]/ph]
 if id in manual:n,page,b=manual[id]
 elif id in sub:
  l,t,r,bt=sub[id];x,y,x2,y2=b;b=[x+(x2-x)*l,y+(y2-y)*t,x+(x2-x)*r,y+(y2-y)*bt]
 d=pdfium.PdfDocument(ROOT/(n+'.pdf'));im=d[page-1].render(scale=5).to_pil().convert('RGB');w,h=im.size
 im=im.crop(tuple(round(v*(w if j%2==0 else h)) for j,v in enumerate(b)))
 bounds=ImageChops.difference(im,Image.new('RGB',im.size,'white')).getbbox()
 if bounds:im=im.crop((max(0,bounds[0]-16),max(0,bounds[1]-16),min(im.width,bounds[2]+16),min(im.height,bounds[3]+16)))
 path=ROOT/f"final-{len(records)+1:02d}.png";im.save(path)
 records.append(dict(path=str(path),source=dict(paper=n,url='https://arxiv.org/pdf/'+PAPERS[n],page=page,figure=c['number'],crop=b,candidate=id)))
assert len(records)==88
hashes=[hashlib.sha256(Path(r['path']).read_bytes()).hexdigest() for r in records];assert len(set(hashes))==88
doc=Document();s=doc.sections[0];s.page_width=Inches(11.69);s.page_height=Inches(8.27)
s.top_margin=s.bottom_margin=s.left_margin=s.right_margin=Inches(.6)
for i,r in enumerate(records):
 im=Image.open(r['path']);iw,ih=im.size;scale=min(10.35/iw,6.7/ih)
 p=doc.add_paragraph();p.alignment=1;p.paragraph_format.space_before=Pt(0);p.paragraph_format.space_after=Pt(0)
 if i:p.paragraph_format.page_break_before=True
 p.add_run().add_picture(r['path'],width=Inches(iw*scale),height=Inches(ih*scale))
doc.core_properties.title='';doc.core_properties.author='';doc.core_properties.comments=''
doc.save(BASE/'论文机制图合集88幅.docx')
(ROOT/'final-sources.json').write_text(json.dumps(records,indent=2),encoding='utf8')
for batch in range(8):
 sheet=Image.new('RGB',(1800,1800),'#ddd');dr=ImageDraw.Draw(sheet)
 for j,r in enumerate(records[batch*12:batch*12+12]):
  im=Image.open(r['path']).convert('RGB');im.thumbnail((580,410));x=j%3*600;y=j//3*450;sheet.paste(im,(x+10,y+30));dr.text((x+8,y+5),str(batch*12+j+1)+' '+str(r['source'].get('candidate','original')),fill='black')
 sheet.save(ROOT/f'final-review-{batch}.jpg',quality=92)
print(json.dumps(dict(figures=len(records),unique_images=len(set(hashes)),papers=len(set(r['source']['paper'] for r in records)),text_paragraphs=sum(bool(p.text) for p in doc.paragraphs))))
