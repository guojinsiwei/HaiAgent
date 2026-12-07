from pathlib import Path
import json
import re
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Cm, Pt, RGBColor

paragraphs = json.loads(Path('tmp/sage-intro-five-1115.json').read_text(encoding='utf8'))
output = Path('outputs/sage-chinese-manuscript-20261115/SAGE 中文引言（五段重写稿）.docx')
paper = Document()
section = paper.sections[0]
section.page_width, section.page_height = Cm(21), Cm(29.7)
section.top_margin, section.bottom_margin = Cm(2.15), Cm(2)
section.left_margin, section.right_margin = Cm(2.35), Cm(2.35)
for name, east, size in [('Normal','宋体',11),('Title','黑体',19)]:
    style = paper.styles[name]
    style.font.name = 'Times New Roman'
    style.font.size = Pt(size)
    style.font.bold = name == 'Title'
    style.font.color.rgb = RGBColor.from_string('191919')
    style.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),east)
    fmt = style.paragraph_format
    fmt.space_before, fmt.space_after = Pt(0), Pt(8 if name=='Normal' else 14)
    fmt.line_spacing=Pt(16.8 if name=='Normal' else 25)
    pr=style.element.get_or_add_pPr()
    for el in pr.findall(qn('w:pBdr')):
        pr.remove(el)
paper.core_properties.title='SAGE 中文引言'
paper.add_paragraph('SAGE　引言', 'Title')
source=Document('C:/Users/54177/Desktop/相关工作.docx')
links={}
for paragraph in source.paragraphs:
    number=re.match(r'^\[(\d+)\]',paragraph.text)
    link=paragraph._p.find(qn('w:hyperlink'))
    if number and link is not None:
        links[number[1]]=paragraph.part.rels[link.get(qn('r:id'))].target_ref
for text in paragraphs:
    p=paper.add_paragraph()
    p.paragraph_format.first_line_indent=Pt(22)
    p.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
    for s in re.split(r'(\[[0-9, ]+\])',text):
        if not s.startswith('['):
            p.add_run(s)
            continue
        for token in re.split(r'(\d+)',s):
            if token not in links:
                p.add_run(token)
                continue
            hl=OxmlElement('w:hyperlink')
            hl.set(qn('r:id'),p.part.relate_to(links[token],RT.HYPERLINK,is_external=True))
            run=OxmlElement('w:r')
            t=OxmlElement('w:t')
            t.text=token
            run.append(t)
            hl.append(run)
            p._p.append(hl)
paper.save(output)
restored=[''.join(p._p.xpath('.//w:t/text()')) for p in Document(output).paragraphs][1:]
assert restored==paragraphs and len(restored)==5
print(output)
