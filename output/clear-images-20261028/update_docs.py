from pathlib import Path
from shutil import copy2
from io import BytesIO
import re,json,hashlib
from PIL import Image
from docx import Document
from docx.shared import Cm,Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.section import WD_SECTION_START,WD_ORIENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ROOT=Path(__file__).resolve().parent
DESKTOP=Path(r'C:\Users\54177\Desktop\大创报销付款详情-20261026')
manifest=json.loads((DESKTOP/'电脑微信完整详情/manifest.json').read_text(encoding='utf-8'))
def date(r):
    m=re.search(r'(\d+)年(\d+)月(\d+)日 (\d+:\d+:\d+)',r['text'])
    return f'{int(m[1]):04}-{int(m[2]):02}-{int(m[3]):02} {m[4]}'
tt=sorted([r for r in manifest if r['platform']=='TaoToken'],key=date)
assert len(tt)==19
assert all(date(r)<'2026-10-23' for r in tt)

def add_page(doc,images,first=False,landscape=False):
    for j,image in enumerate(images):
        p=doc.add_paragraph();pf=p.paragraph_format
        pf.page_break_before=not first and j==0
        pf.space_before=Pt(0);pf.space_after=Pt(4 if len(images)>1 and j==0 else 0)
        pf.line_spacing=1;pf.keep_together=True
        p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        im=Image.open(image)
        maxw,maxh=(27,18) if landscape else (18,12.9 if len(images)>1 else 26.5)
        width=min(maxw,maxh*im.width/im.height)
        run=p.add_run();run.font.size=Pt(1);run.add_picture(str(image),width=Cm(width))

for kind,name,expected in [('ds','DeepSeek官方支付截图及发票',21),('tao','TaoToken两个账号支付截图',35)]:
    source=DESKTOP/(name+'.docx');copy2(source,ROOT/('高清处理前备份-'+name+'.docx'))
    doc=Document(source);assert len(doc.inline_shapes)==expected
    original=[]
    folder=ROOT/(kind+'-original');folder.mkdir(exist_ok=True)
    for i,shape in enumerate(doc.inline_shapes):
        part=doc.part.related_parts[shape._inline.graphic.graphicData.pic.blipFill.blip.embed]
        out=folder/f'{i:02}.png'
        # Preserve existing evidence bytes, including PNGs from the browser and original JPEG phone sources.
        out.write_bytes(part.blob);original.append(out)
    if kind=='ds':
        payment=[ROOT/f'DS-phone-{i}.png' for i in range(1,8)]
        payment+=sorted(ROOT.glob('DS-??-2026-*.png'))
        payment+=[ROOT/'DS-15-clean.png']
        assert len(payment)==15
        portrait=[[ROOT/'DeepSeek-invoice-rotated.png']]
        portrait += [[p] for p in payment[:7]]
        portrait += [payment[i:i+2] for i in range(7,15,2)]
        portrait += [[p] for p in original[16:19]]
        order=original[19:]
    else:
        payment=[ROOT/(Path(r['filename']).stem+'-clean.png') for r in tt]
        portrait=[[ROOT/'TaoToken-644-invoice-rotated.png'],[ROOT/'TaoToken-2441-invoice.png']]
        portrait += [payment[i:i+2] for i in range(0,19,2)]
        portrait += [[p] for p in original[21:26]]
        order=original[26:]
    assert all(p.exists() for page in portrait for p in page)
    for e in list(doc._element.body):
        if not e.tag.endswith('sectPr'):doc._element.body.remove(e)
    section=doc.sections[0]
    section.orientation=WD_ORIENT.PORTRAIT
    section.page_width,section.page_height=Cm(21),Cm(29.7)
    section.top_margin=section.bottom_margin=Cm(1.2)
    section.left_margin=section.right_margin=Cm(1.3)
    align=section._sectPr.find(qn('w:vAlign'))
    if align is None:align=OxmlElement('w:vAlign');section._sectPr.append(align)
    align.set(qn('w:val'),'center')
    setting=doc.settings.element.find(qn('w:doNotAutoCompressPictures'))
    if setting is None:doc.settings.element.append(OxmlElement('w:doNotAutoCompressPictures'))
    for i,page in enumerate(portrait):add_page(doc,page,first=i==0)
    section=doc.add_section(WD_SECTION_START.NEW_PAGE)
    section.orientation=WD_ORIENT.LANDSCAPE
    section.page_width,section.page_height=Cm(29.7),Cm(21)
    section.top_margin=section.bottom_margin=section.left_margin=section.right_margin=Cm(1.2)
    for i,image in enumerate(order):add_page(doc,[image],first=i==0,landscape=True)
    out=ROOT/source.name;doc.save(out)
    check=Document(out)
    assert len(check.inline_shapes)==expected
    assert not any(p.text for p in check.paragraphs) and not check.tables
    print(name,'payment images',len(payment),'total images',len(check.inline_shapes),'pages',len(portrait)+len(order))
