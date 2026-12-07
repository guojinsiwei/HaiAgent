from pathlib import Path
import json,zipfile
from PIL import Image
from docx import Document
from docx.shared import Inches,Pt
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
ROOT=Path(__file__).resolve().parent
rs=json.loads((ROOT/'sources.json').read_text(encoding='utf-8'))
doc=Document();sec=doc.sections[0]
sec.page_width=Inches(11.69);sec.page_height=Inches(8.27)
sec.top_margin=sec.bottom_margin=sec.left_margin=sec.right_margin=Inches(.55)
v=OxmlElement('w:vAlign');v.set(qn('w:val'),'center');sec._sectPr.append(v)
for i,r in enumerate(rs):
 im=Image.open(r['path']);iw,ih=im.size;s=min(10.45/iw,6.85/ih)
 p=doc.add_paragraph();p.alignment=1;p.paragraph_format.space_before=Pt(0);p.paragraph_format.space_after=Pt(0)
 if i:p.paragraph_format.page_break_before=True
 p.add_run().add_picture(r['path'],width=Inches(iw*s),height=Inches(ih*s))
doc.core_properties.title='';doc.core_properties.author='';doc.core_properties.comments=''
target=ROOT/f'智能体机制图排版参考_{len(rs)}幅_纯图片.docx';doc.save(target)
(ROOT/'论文图片来源.txt').write_text('共 '+str(len(rs))+' 幅，'+str(len({r['paper'] for r in rs}))+' 篇论文。前 44 幅为本轮新增检索图片；其余为既有素材重新筛选。\n\n'+'\n\n'.join(f"文档第 {r['document_page']} 页 | {r['paper']} | Figure {r['figure']} | 论文第 {r['page']} 页\n{r['url']}" for r in rs),encoding='utf-8')
with zipfile.ZipFile(target) as z:
 from lxml import etree
 xml=etree.fromstring(z.read('word/document.xml'));ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main','pic':'http://schemas.openxmlformats.org/drawingml/2006/picture'}
 assert len(xml.xpath('//w:t',namespaces=ns))==0
 assert len(xml.xpath('//pic:pic',namespaces=ns))==len(rs)
print(json.dumps({'count':len(rs),'path':str(target)},ensure_ascii=True))
