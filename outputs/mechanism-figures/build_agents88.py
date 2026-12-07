from agents_collect import ROOT,PAPERS
from pathlib import Path
import json,hashlib
import pypdfium2 as pdfium
from PIL import Image,ImageChops,ImageDraw
from docx import Document
from docx.shared import Inches,Pt
BASE=ROOT.parent
IDS=[0,1,5,7,13,24,25,27,35,39,40,42,45,46,50,51,52,53,54,60,67,77,79,81,83,88,89,94,93,96,101,108,109,110,120,121,123,128,142,143,144,148,149,150,154,157,160,161,162,167,170,173,176,179,180,181,182,183,187,190,201,211,213,216,227,228,229,232,233,234,237,241,258,259,270,275,278,283,284,290,293,296,304,305,312,314,317,318]
cs={c['id']:c for c in json.loads((ROOT/'all-candidates.json').read_text()) if 'id'in c}
sub={42:(0,.07,1,1),51:(0,.60,1,1),60:(0,.07,1,1),67:(0,.12,1,1),81:(.49,.13,1,1),89:(.09,.08,1,1),
94:(.035,.12,.51,.99),93:(.52,.12,1,.93),101:(0,.07,1,1),143:(0,.06,1,1),144:(0,.10,1,1),149:(0,.12,1,1),
167:(0,.065,1,1),170:(0,.13,1,1),173:(0,.08,1,1),183:(0,.13,1,1),187:(0,.065,1,1),213:(0,.10,1,1),
227:(.11,.12,.75,.82),228:(.09,.28,.70,1),229:(.13,.16,1,1),232:(.025,0,1,1),233:(0,.08,1,1),
258:(0,.07,1,1),284:(.055,0,1,1)}
records=[]
assert len(IDS)==88 and len(set(IDS))==88
for id in IDS:
 c=cs[id];n=c['paper'];page=c['page'];pw,ph=c['size'];b=[c['box'][0]/pw,c['box'][1]/ph,c['box'][2]/pw,c['box'][3]/ph]
 if id==93:
  c0=cs[94];b=[c0['box'][0]/pw,c0['box'][1]/ph,c0['box'][2]/pw,c0['box'][3]/ph]
 manual={81:(.51,.452,.83,.714),227:(.43,.16,.83,.344),228:(.555,.76,.83,.887),229:(.532,.293,.825,.429)}
 if id in manual:b=list(manual[id])
 elif id in sub:
  l,t,r,bt=sub[id];x,y,x2,y2=b;b=[x+(x2-x)*l,y+(y2-y)*t,x+(x2-x)*r,y+(y2-y)*bt]
 d=pdfium.PdfDocument(ROOT/(n+'.pdf'));im=d[page-1].render(scale=5).to_pil().convert('RGB');w,h=im.size
 im=im.crop(tuple(round(v*(w if j%2==0 else h)) for j,v in enumerate(b)))
 bounds=ImageChops.difference(im,Image.new('RGB',im.size,'white')).getbbox()
 if bounds:im=im.crop((max(0,bounds[0]-18),max(0,bounds[1]-18),min(im.width,bounds[2]+18),min(im.height,bounds[3]+18)))
 path=ROOT/f"final-{len(records)+1:02d}.png";im.save(path)
 records.append(dict(path=str(path),paper=n,url='https://arxiv.org/pdf/'+PAPERS[n],page=page,figure=c['number'],crop=b,candidate=id))
hashes=[hashlib.sha256(Path(r['path']).read_bytes()).hexdigest() for r in records];assert len(set(hashes))==88
doc=Document();s=doc.sections[0];s.page_width=Inches(11.69);s.page_height=Inches(8.27)
s.top_margin=s.bottom_margin=s.left_margin=s.right_margin=Inches(.6)
for i,r in enumerate(records):
 im=Image.open(r['path']);iw,ih=im.size;scale=min(10.35/iw,6.7/ih)
 p=doc.add_paragraph();p.alignment=1;p.paragraph_format.space_before=Pt(0);p.paragraph_format.space_after=Pt(0)
 if i:p.paragraph_format.page_break_before=True
 p.add_run().add_picture(r['path'],width=Inches(iw*scale),height=Inches(ih*scale))
doc.core_properties.title='';doc.core_properties.author='';doc.core_properties.comments=''
doc.save(BASE/'智能体探索_多智能体_自进化机制图88幅.docx')
(ROOT/'final-sources.json').write_text(json.dumps(records,indent=2),encoding='utf8')
for batch in range(8):
 sheet=Image.new('RGB',(1800,1800),'#ddd');dr=ImageDraw.Draw(sheet)
 for j,r in enumerate(records[batch*12:batch*12+12]):
  im=Image.open(r['path']).convert('RGB');im.thumbnail((580,410));x=j%3*600;y=j//3*450;sheet.paste(im,(x+10,y+30));dr.text((x+8,y+5),str(batch*12+j+1)+' '+str(r['candidate'])+' '+r['paper'],fill='black')
 sheet.save(ROOT/f'final-review-{batch}.jpg',quality=92)
print(json.dumps(dict(figures=len(records),unique_images=len(set(hashes)),papers=len(set(r['paper'] for r in records)),text_paragraphs=sum(bool(p.text) for p in doc.paragraphs))))
