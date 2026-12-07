from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from pathlib import Path
import re
base=Path(r'C:\Users\54177\Documents\ChatGPT\mcts')
text=(base/'reports/success-audit-20261115/成功率审计.md').read_text(encoding='utf-8')
doc=Document(); sec=doc.sections[0]; sec.top_margin=sec.bottom_margin=Cm(1.7); sec.left_margin=sec.right_margin=Cm(1.6)
style=doc.styles['Normal']; style.font.name='宋体'; style._element.rPr.rFonts.set(qn('w:eastAsia'),'宋体'); style.font.size=Pt(10)
t=doc.add_table(rows=0, cols=5); t.alignment=WD_TABLE_ALIGNMENT.CENTER; t.style='Table Grid'; t.autofit=False
widths=[4.8,3.3,2.5,2.2,3.1]
for col,w in zip(t.columns,widths): col.width=Cm(w)
def row(values, bold=False):
 c=t.add_row().cells
 for i,(cell,val) in enumerate(zip(c,values)):
  cell.width=Cm(widths[i]); cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
  p=cell.paragraphs[0]; p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after=Pt(0); p.paragraph_format.space_before=Pt(1)
  run=p.add_run(val); run.bold=bold; run.font.color.rgb=RGBColor(0,0,0)
 return c
c=row(['GLM 各方法实验成功率','','','',''],True); c[0].merge(c[4])
c=row(['截至 2026-11-15 14:52（北京时间）；模型：glm-5.3-flash','','','','']); c[0].merge(c[4])
c=row(['成功率＝满分题数／有效评分题数；覆盖率＝有效评分题数／冻结测试题数。','','','','']); c[0].merge(c[4])
row(['基准','方法','满分／有效','成功率','有效覆盖率'],True)
section=''
for line in text.splitlines():
 if line.startswith('## '): section=line[3:]
 if line.startswith('| glm-5.3-flash |'):
  vals=[x.strip() for x in line.strip('|').split('|')]
  if len(vals)>=9:
   row([section, vals[1], vals[2], vals[3], vals[7]])
c=row(['— 表示该组无可报告的有效成绩；无分终态未计入成功率分母。','','','','']); c[0].merge(c[4])
# repeat table headers only on pages after first is not appropriate for title rows; mark column heading
trPr=t.rows[3]._tr.get_or_add_trPr(); hdr=OxmlElement('w:tblHeader'); hdr.set(qn('w:val'),'true'); trPr.append(hdr)
for r in t.rows:
 pr=r._tr.get_or_add_trPr(); pr.append(OxmlElement('w:cantSplit'))
out=base/'reports/GLM各方法实验成功率.docx'; doc.save(out); print(out, len(t.rows))
