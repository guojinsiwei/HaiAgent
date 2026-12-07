from pathlib import Path
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

root = Path(__file__).resolve().parent
doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.top_margin, sec.bottom_margin = Cm(2.3), Cm(2.2)
sec.left_margin = sec.right_margin = Cm(2.4)
for style in doc.styles:
    for border in list(style.element.iter(qn('w:pBdr'))):
        border.getparent().remove(border)
for name, size, east, bold in [('Normal',11,'宋体',False),('Title',24,'黑体',True),('Subtitle',12,'宋体',False),('Heading 1',15,'黑体',True),('Heading 2',12,'黑体',True)]:
    s = doc.styles[name]
    s.font.name = 'Times New Roman'
    s.font.size, s.font.bold = Pt(size), bold
    s.font.color.rgb = RGBColor(0,0,0)
    f = s.element.get_or_add_rPr().find(qn('w:rFonts'))
    for key in list(f.attrib):
        if 'theme' in key.lower(): del f.attrib[key]
    for k,v in [('ascii','Times New Roman'),('hAnsi','Times New Roman'),('eastAsia',east)]:f.set(qn('w:'+k),v)
    s.paragraph_format.line_spacing = 1.25
    s.paragraph_format.space_after = Pt(6)
    if name.startswith('Heading'):
        s.paragraph_format.space_before = Pt(12 if name=='Heading 1' else 6)
        s.paragraph_format.keep_with_next = True
normal = doc.styles['Normal']
normal.paragraph_format.first_line_indent = Cm(.74)
normal.paragraph_format.widow_control = True
footer = sec.footer.paragraphs[0]
footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
footer.paragraph_format.first_line_indent = Cm(0)
r=footer.add_run();r.font.size=Pt(9)
field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');r._r.addnext(field)
table = None
for line in (root/'content.txt').read_text(encoding='utf-8').splitlines():
    kind, _, text = line.partition(' ')
    if not line.strip():continue
    if kind=='TITLE':
        p=doc.add_paragraph(text,'Title');p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.first_line_indent=Cm(0);p.paragraph_format.space_after=Pt(12)
    elif kind=='SUBTITLE':
        p=doc.add_paragraph(text,'Subtitle');p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.first_line_indent=Cm(0);p.paragraph_format.space_after=Pt(20)
    elif kind in ('H1','H2'):
        p=doc.add_paragraph(text,'Heading 1' if kind=='H1' else 'Heading 2')
        p.paragraph_format.first_line_indent=Cm(0)
    elif kind in ('P','LEAD','REF'):
        p=doc.add_paragraph(text)
        p.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
        if kind in ('LEAD','REF'):p.paragraph_format.first_line_indent=Cm(0)
        if kind=='REF':
            p.paragraph_format.line_spacing=1.15
            for r in p.runs:r.font.size=Pt(9.5)
    elif kind=='TABLE':
        table=doc.add_table(rows=1,cols=3);table.style='Table Grid'
        for cell, label in zip(table.rows[0].cells,text.split('|')):
            cell.text=label
            shd=OxmlElement('w:shd');shd.set(qn('w:fill'),'EDEDED');cell._tc.get_or_add_tcPr().append(shd)
            for r in cell.paragraphs[0].runs:r.bold=True
        repeat=OxmlElement('w:tblHeader');table.rows[0]._tr.get_or_add_trPr().append(repeat)
    elif kind=='ROW':
        cells=table.add_row().cells
        for c,t in zip(cells,text.split('|')):c.text=t
    elif kind=='ENDTABLE':
        for row in table.rows:
            no=OxmlElement('w:cantSplit');row._tr.get_or_add_trPr().append(no)
            for i,c in enumerate(row.cells):
                c.width=Cm([9.3,3.4,3.5][i])
                for p in c.paragraphs:
                    p.paragraph_format.first_line_indent=Cm(0)
                    p.paragraph_format.space_after=Pt(4)
                    p.paragraph_format.space_before=Pt(4)
                    for r in p.runs:r.font.size=Pt(10)
        table=None
doc.core_properties.title='SAGE 项目总结'
doc.core_properties.subject='研究问题 相关工作 算法设计 系统实现与实验认识'
doc.core_properties.author=''
doc.core_properties.last_modified_by=''
dest=root/'SAGE项目总结.docx'
doc.save(dest)
check=Document(dest)
texts='\n'.join(p.text for p in check.paragraphs)+'\n'+'\n'.join(c.text for t in check.tables for r in t.rows for c in r.cells)
assert all(t in texts for t in ['hypothesis','source_steps','57.3%','参考文献'])
assert '不是' not in texts and '并非' not in texts
print(dest)
print('Characters:',len(texts))
