import json
import re
from pathlib import Path
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Cm, Pt, RGBColor

source = json.loads(Path("tmp/sage-cn-intro-related-1115.json").read_text(encoding="utf8"))
out = Path("outputs/sage-chinese-manuscript-20261115/SAGE 引言与相关工作（中文版）.docx")
out.parent.mkdir(parents=True, exist_ok=True)
d = Document()
s = d.sections[0]
s.page_width, s.page_height = Cm(21), Cm(29.7)
s.top_margin, s.bottom_margin = Cm(1.8), Cm(1.85)
s.left_margin, s.right_margin = Cm(2.15), Cm(2.15)
for name, cn, size in [('Normal','宋体',10.5),('Title','黑体',19),('Heading 1','黑体',15),('Heading 2','黑体',12)]:
    st = d.styles[name]
    st.font.name = 'Times New Roman'
    st.font.size = Pt(size)
    st.font.color.rgb = RGBColor.from_string('171717')
    st.font.bold = name != 'Normal'
    st.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),cn)
    fmt = st.paragraph_format
    fmt.line_spacing = Pt(14.5 if name=='Normal' else size+4)
    fmt.space_before = Pt(0 if name in ('Title','Normal') else 6)
    fmt.space_after = Pt(2.7 if name=='Normal' else 5)
    pr=st.element.get_or_add_pPr()
    for b in pr.findall(qn('w:pBdr')):
        pr.remove(b)
d.core_properties.title = 'SAGE 引言与相关工作'
expected = []
def paragraph(txt,style='Normal',indent=True):
    p=d.add_paragraph(style=style)
    if style=='Normal' and indent:
        p.paragraph_format.first_line_indent=Pt(22)
    for i,part in enumerate(txt.split('**')):
        if part:
            run=p.add_run(part)
            if i%2: run.bold=True
    expected.append(txt.replace('**',''))
    return p
paragraph('SAGE 引言与相关工作','Title')
paragraph('1　引言','Heading 1')
for text in source['intro']: paragraph(text)
paragraph('本文的主要贡献如下。',indent=False)
for text in source['contrib']:
    p=paragraph(text,indent=False)
    p.paragraph_format.left_indent=Pt(16)
    p.paragraph_format.first_line_indent=Pt(-16)
p=paragraph('2　相关工作','Heading 1')
p.paragraph_format.page_break_before=True
count=0
for text in source['related']:
    if text.startswith('#'):
        count+=1
        paragraph(f'2.{count}　'+text.removeprefix('# ').replace('**',''),'Heading 2')
    else:
        paragraph(text)
# Keep the existing numbered sources and their paper links together.
old=Document('C:/Users/54177/Desktop/相关工作.docx')
p=paragraph('参考文献','Heading 1')
p.paragraph_format.page_break_before=True
refs=[p for p in old.paragraphs if re.match(r'^\[\d+\]',p.text)]
assert len(refs)==10
for oldp in refs:
    title=oldp.text.split('原文链接')[0].strip()
    p=d.add_paragraph()
    p.paragraph_format.left_indent=Pt(21)
    p.paragraph_format.first_line_indent=Pt(-21)
    p.paragraph_format.space_after=Pt(7)
    link=oldp._p.find(qn('w:hyperlink'))
    if link is None:
        p.add_run(title)
    else:
        rel=oldp.part.rels[link.get(qn('r:id'))]
        number, label=title.split(' ',1)
        p.add_run(number+' ')
        hl=OxmlElement('w:hyperlink')
        hl.set(qn('r:id'),p.part.relate_to(rel.target_ref,RT.HYPERLINK,is_external=True))
        run=OxmlElement('w:r')
        txt=OxmlElement('w:t')
        txt.text=label
        run.append(txt)
        hl.append(run)
        p._p.append(hl)
footer=s.footer.paragraphs[0]
footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
field=OxmlElement('w:fldSimple')
field.set(qn('w:instr'),'PAGE')
footer._p.append(field)
d.save(out)
check=Document(out)
actual=[''.join(p._p.xpath('.//w:t/text()')) for p in check.paragraphs]
assert actual[:len(expected)]==expected
assert len(refs)==len(actual)-len(expected) and count==3
print(out, len(actual))
