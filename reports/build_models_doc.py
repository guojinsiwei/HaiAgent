from docx import Document
from docx.shared import Cm,Pt,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from pathlib import Path
from collections import OrderedDict
b=Path(r'C:\Users\54177\Documents\ChatGPT\mcts'); src=(b/'reports/success-audit-20261115/成功率审计.md').read_text(encoding='utf-8')
models=['glm-5.3-flash','gemini-3-flash','gpt-6.1-sol']; data=OrderedDict((m,OrderedDict()) for m in models); section=''
for line in src.splitlines():
 if line.startswith('## '): section=line[3:]
 for model in models:
  if line.startswith('| '+model+' |'):
   a=[x.strip() for x in line.strip('|').split('|')]
   data[model].setdefault(section,[]).append([a[1],a[2],a[3],a[7]])
d=Document(); s=d.sections[0]; s.top_margin=s.bottom_margin=Cm(1.6); s.left_margin=s.right_margin=Cm(1.8)
n=d.styles['Normal']; n.font.name='宋体'; n._element.rPr.rFonts.set(qn('w:eastAsia'),'宋体'); n.font.size=Pt(10)
def populate(table, vals, bold=False, merge=False):
 c=table.add_row().cells
 if merge: c[0].merge(c[-1]); c=[c[0]]
 for cell,val in zip(c,vals):
  cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER; p=cell.paragraphs[0]; p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_before=Pt(1); p.paragraph_format.space_after=Pt(1)
  r=p.add_run(val); r.bold=bold; r.font.color.rgb=RGBColor(0,0,0)
 table.rows[-1]._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
for model,groups in data.items():
 for bench,rows in groups.items():
  t=d.add_table(rows=0, cols=4); t.style='Table Grid'; t.alignment=WD_TABLE_ALIGNMENT.CENTER; t.autofit=False
  for col,w in zip(t.columns,[4.4,3.4,3.2,5.2]): col.width=Cm(w)
  populate(t,[f'API：{model}    Benchmark：{bench}'],True,True)
  populate(t,['Baseline','满分／有效','成功率','有效覆盖率'],True)
  for r in rows: populate(t,r)
  populate(t,['截至 2026-11-15 14:52；成功率＝满分数／有效评分题数；— 表示无可报告成绩'],False,True)
  p=d.add_paragraph(); p.paragraph_format.space_before=Pt(0); p.paragraph_format.space_after=Pt(0); p.paragraph_format.line_spacing=Pt(5); p.add_run().font.size=Pt(5)
out=b/'reports/GLM_Gemini_GPT实验成功率.docx'; d.save(out); print('tables',len(d.tables), 'rows', sum(len(t.rows) for t in d.tables))
