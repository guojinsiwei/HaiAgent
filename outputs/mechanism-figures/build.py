from collect import ROOT,papers
import pypdfium2 as pdfium
from PIL import Image,ImageChops
from docx import Document
from docx.shared import Inches,Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.section import WD_SECTION_START
import json
# Normalized page coordinates, excluding captions and surrounding text.
figs=[
 ('transformer',4,(.23,.085,.78,.315),'Figure 2'),
 ('cbam',5,(.10,.060,.91,.345),'Figure 2'),
 ('swin',2,(.495,.090,.895,.211),'Figure 2'),
 ('swin',5,(.080,.085,.470,.170),'Figure 4'),
 ('senet',2,(.17,.085,.80,.194),'Figure 1'),
 ('senet',4,(.130,.335,.445,.540),'Figure 3'),
 ('lora',1,(.630,.660,.830,.800),'Figure 1'),
 ('gat',4,(.170,.100,.830,.344),'Figure 1')]
doc=Document();s=doc.sections[0]
s.page_width=Inches(11.69);s.page_height=Inches(8.27)
s.top_margin=s.bottom_margin=Inches(.65);s.left_margin=s.right_margin=Inches(.65)
records=[];images=[]
for i,(name,page,box,label) in enumerate(figs):
 pdf=pdfium.PdfDocument(ROOT/(name+'.pdf'));im=pdf[page-1].render(scale=5).to_pil().convert('RGB')
 w,h=im.size;im=im.crop(tuple(round(v*(w if j%2==0 else h)) for j,v in enumerate(box)))
 bounds=ImageChops.difference(im,Image.new('RGB',im.size,'white')).getbbox()
 if bounds: im=im.crop((max(0,bounds[0]-15),max(0,bounds[1]-15),min(im.width,bounds[2]+15),min(im.height,bounds[3]+15)))
 path=ROOT/f'figure-{i+1:02d}.png';im.save(path);images.append(im)
 p=doc.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER
 p.paragraph_format.space_before=Pt(0);p.paragraph_format.space_after=Pt(0)
 if i:p.paragraph_format.page_break_before=True
 iw,ih=im.size;scale=min(10.25/iw,6.65/ih)
 p.add_run().add_picture(str(path),width=Inches(iw*scale),height=Inches(ih*scale))
 records.append(dict(paper=name,url=papers[name],page=page,figure=label,crop=box))
doc.core_properties.title='';doc.core_properties.author='';doc.core_properties.comments=''
doc.save(ROOT/'论文机制图合集.docx')
(ROOT/'sources.json').write_text(json.dumps(records,indent=2))
sheet=Image.new('RGB',(1600,1600),'#ddd')
for i,im in enumerate(images):
 im.thumbnail((780,370));sheet.paste(im,((i%2)*800+10,(i//2)*400+10))
sheet.save(ROOT/'crops-review.png')
print('Created',len(figs),'figures; text paragraphs:',sum(bool(p.text) for p in doc.paragraphs))

