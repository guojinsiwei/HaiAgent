from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm,Pt,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pathlib import Path
import re
p=Path(r'C:\Users\54177\Documents\ChatGPT\mcts\reports'); src=Document(p/'GLM_Gemini_GPT实验成功率_更新.docx')
rows=[]
for t in src.tables:
 title=t.cell(0,0).text; match=re.search(r'API\s*[:：]\s*(.*?)\s+Benchmark\s*[:：]\s*(.*)',title)
 if not match: continue
 model,benchmark=match.groups(); vals={}
 for row in t.rows[2:-1]:
  c=row.cells; name=c[0].text.strip(); ratio=c[1].text.strip(); pct=c[2].text.strip(); vals[name]=(pct,ratio,any(cell._tc.tcPr.find(qn('w:shd')) is not None for cell in c))
 rows.append((model,benchmark,vals))
d=Document(); s=d.sections[0]; s.orientation=WD_ORIENT.LANDSCAPE; s.page_width,s.page_height=Cm(29.7),Cm(21); s.left_margin=s.right_margin=Cm(1.6); s.top_margin=s.bottom_margin=Cm(1.7)
style=d.styles['Normal']; style.font.name='Times New Roman'; style._element.rPr.rFonts.set(qn('w:eastAsia'),'宋体'); style.font.size=Pt(10)
t=d.add_table(rows=0,cols=7); t.alignment=WD_TABLE_ALIGNMENT.CENTER; t.autofit=False
widths=[3.5,4.5,3.6,3.6,3.6,3.6,3.6]
for c,w in zip(t.columns,widths): c.width=Cm(w)
def addrow(vals,bold=False,merge=False):
 cells=t.add_row().cells
 if merge: cells[0].merge(cells[-1]); cells=[cells[0]]
 for i,(c,v) in enumerate(zip(cells,vals)):
  if not merge: c.width=Cm(widths[i])
  c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER; para=c.paragraphs[0]; para.alignment=WD_ALIGN_PARAGRAPH.CENTER; para.paragraph_format.space_before=Pt(3); para.paragraph_format.space_after=Pt(3)
  run=para.add_run(v); run.bold=bold; run.font.color.rgb=RGBColor(0,0,0)
 t.rows[-1]._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
 return cells
addrow(['不同 API 与方法在各基准上的实验结果'],True,True)
addrow(['API','Benchmark','VLAA-GUI','Agent S3','AFlow','ADAS','ZH_B'],True)
methods=['VLAA-GUI','Agent S3','AFlow','ADAS','ZH_B']
for model,benchmark,vals in rows:
 values=[]
 for method in methods:
  if method in vals:
   pct,ratio,_=vals[method]; values.append('—' if pct in ('—','-') else f'{pct}\n({ratio})')
  else: values.append('—')
 cells=addrow([model,benchmark]+values)
 for i,method in enumerate(methods):
  if method in vals and vals[method][2]:
   shd=OxmlElement('w:shd'); shd.set(qn('w:val'),'clear'); shd.set(qn('w:fill'),'FFFF00'); cells[i+2]._tc.get_or_add_tcPr().append(shd)
addrow(['数值为成功率（满分数／有效评分题数）；黄色表示对应行的最高成功率；— 表示无可报告成绩。'],False,True)
addrow(['GPT 的 OSWorld Verified 数据截至 2026-11-16 20:00，其余数据截至 2026-11-15 14:52。'],False,True)
# academic horizontal rules only
pr=t._tbl.tblPr; borders=OxmlElement('w:tblBorders')
for edge in ['top','left','bottom','right','insideH','insideV']:
 e=OxmlElement('w:'+edge); e.set(qn('w:val'),'single' if edge in ['top','bottom'] else 'nil'); e.set(qn('w:sz'),'10'); e.set(qn('w:color'),'000000'); borders.append(e)
pr.append(borders)
for index in [1,len(t.rows)-3]:
 for cell in t.rows[index].cells:
  tcpr=cell._tc.get_or_add_tcPr(); b=OxmlElement('w:tcBorders'); e=OxmlElement('w:bottom'); e.set(qn('w:val'),'single'); e.set(qn('w:sz'),'6'); e.set(qn('w:color'),'000000'); b.append(e); tcpr.append(b)
out=p/'实验成功率_论文汇总表.docx'; d.save(out); print('rows',len(rows),[(r[0],r[1]) for r in rows])
