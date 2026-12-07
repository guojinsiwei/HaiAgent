from pathlib import Path
import json, hashlib
from PIL import Image, ImageChops, ImageDraw
import pypdfium2 as pdfium
from docx import Document
from docx.shared import Inches, Pt
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

OUT=Path(__file__).resolve().parent
ROOT=OUT.parent/'mechanism-figures'/'agents'
sources=json.loads((ROOT/'final-sources.json').read_text(encoding='utf8'))
records=[]
for n in [65,41,25,68,80,39,3,38,23,5,8,67]:
    r=dict(sources[n-1]);r['previous_collection_index']=n;records.append(r)
cs=json.loads((ROOT/'all-candidates.json').read_text(encoding='utf8'))
c=next(c for c in cs if c.get('id')==78)
extras=[dict(paper='aflow',page=c['page'],figure=c['number'],box=c['box'],url='https://arxiv.org/pdf/'+c['arxiv']),
        dict(paper='agentsquare',page=5,figure=3,box=[139,82,471,281],url=sources[24]['url'])]
for r in extras:
    pdf=pdfium.PdfDocument(ROOT/(r['paper']+'.pdf'))
    im=pdf[r['page']-1].render(scale=5).to_pil().convert('RGB')
    im=im.crop(tuple(round(x*5) for x in r['box']))
    bbox=ImageChops.difference(im,Image.new('RGB',im.size,'white')).getbbox()
    if bbox: im=im.crop((max(0,bbox[0]-15),max(0,bbox[1]-15),min(im.width,bbox[2]+15),min(im.height,bbox[3]+15)))
    path=OUT/(r['paper']+'-figure'+str(r['figure'])+'.png');im.save(path)
    r['path']=str(path);records.append(r)
# Put the central search loop before the broader layout references.
records.insert(6,records.pop(12))
doc=Document();sec=doc.sections[0]
sec.page_width=Inches(11.69);sec.page_height=Inches(8.27)
sec.top_margin=sec.bottom_margin=sec.left_margin=sec.right_margin=Inches(.55)
v=OxmlElement('w:vAlign');v.set(qn('w:val'),'center');sec._sectPr.append(v)
for i,r in enumerate(records):
    im=Image.open(r['path']);iw,ih=im.size;s=min(10.45/iw,6.85/ih)
    p=doc.add_paragraph();p.alignment=1
    p.paragraph_format.space_before=Pt(0);p.paragraph_format.space_after=Pt(0)
    if i:p.paragraph_format.page_break_before=True
    p.add_run().add_picture(r['path'],width=Inches(iw*s),height=Inches(ih*s))
    r['document_page']=i+1;r['image_sha256']=hashlib.sha256(Path(r['path']).read_bytes()).hexdigest()
doc.core_properties.title='';doc.core_properties.author='';doc.core_properties.comments=''
target=OUT/'图三02相近排版论文原图14幅.docx';doc.save(target)
(OUT/'sources.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf8')
(OUT/'论文图片来源.txt').write_text('\n\n'.join(f"第 {r['document_page']} 页 | {r['paper']} | Figure {r['figure']} | 原文第 {r['page']} 页\n{r['url']}" for r in records),encoding='utf8')
assert len(records)==14 and len({r['image_sha256'] for r in records})==14
assert all(not p.text for p in doc.paragraphs)
print(json.dumps({'images':len(records),'papers':len({r['paper'] for r in records}),'added_text_paragraphs':0,'docx':str(target)},ensure_ascii=False))
