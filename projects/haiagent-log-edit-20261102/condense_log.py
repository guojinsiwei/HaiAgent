from pathlib import Path
from docx import Document
from docx.shared import Pt, RGBColor, Cm
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

base = Path(__file__).resolve().parent
doc = Document(base / 'HaiAgent团队研发日志_润色版.docx')
body = doc._element.body
for el in list(body):
    if el.tag != qn('w:sectPr'):
        body.remove(el)

def text(p, value, size=12, bold=False):
    r = p.add_run(value)
    r.font.name = '宋体'
    r._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), '黑体' if bold else '宋体')
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = RGBColor(0,0,0)
    p.paragraph_format.line_spacing = 1.35
    p.paragraph_format.space_after = Pt(8)

p = doc.add_paragraph(style='Title')
text(p, 'HaiAgent 团队研发日志', 18, True)
p = doc.add_paragraph()
text(p, '2026 年 10 月 26 日至 11 月 1 日')
p = doc.add_paragraph()
text(p, '本周工作', 13, True)
p = doc.add_paragraph()
text(p, '本周继续将 HLD 方法迁移到桌面 GUI 任务，完成 OSWorld 桌面预检，并整理相关评测任务。同时补齐 CLI 历史源码和 DSH、Recuris、TACO 对比材料。')
p = doc.add_paragraph()
text(p, '人员分工', 13, True)
table = doc.add_table(rows=4, cols=2)
table.autofit = False
table.columns[0].width = Cm(2.5)
table.columns[1].width = Cm(14.3)
data = [
    ['成员', '分工'],
    ['李泽昊', '负责 HLD 方法改进、GUI 迁移及方案汇报。'],
    ['霍彦凯', '负责评测环境、任务运行和结果汇总。'],
    ['鲁天昱', '负责 DSH、Recuris、TACO 对比方法适配及材料整理。'],
]
for i, row in enumerate(table.rows):
    for j, cell in enumerate(row.cells):
        cell.width = Cm(2.5 if j == 0 else 14.3)
        text(cell.paragraphs[0], data[i][j], 11, i == 0)
        tcpr = cell._tc.get_or_add_tcPr()
        borders = OxmlElement('w:tcBorders')
        for edge in ('top','left','bottom','right'):
            e = OxmlElement('w:'+edge)
            for key, value in [('val','single'),('sz','4'),('color','999999')]:
                e.set(qn('w:'+key),value)
            borders.append(e)
        tcpr.append(borders)
        shade = OxmlElement('w:shd')
        shade.set(qn('w:fill'),'FFFFFF')
        tcpr.append(shade)
for section in doc.sections:
    for hf in (section.header,section.footer,section.first_page_header,section.first_page_footer,section.even_page_header,section.even_page_footer):
        for el in list(hf._element):
            hf._element.remove(el)
        hf._element.append(OxmlElement('w:p'))
out = base / 'HaiAgent团队研发日志_周报简版.docx'
doc.save(out)
print(out)
