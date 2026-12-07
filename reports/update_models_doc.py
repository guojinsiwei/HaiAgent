from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from pathlib import Path
import json, collections
base=Path(r'C:\Users\54177\Documents\ChatGPT\mcts'); p=base/'reports'; doc=Document(p/'GLM_Gemini_GPT实验成功率_标黄.docx')
for t in list(doc.tables):
 if 'OSWorld Verified' in t.cell(0,0).text and '15 步' in t.cell(0,0).text:
  e=t._element; n=e.getnext(); e.getparent().remove(e)
  if n is not None and n.tag==qn('w:p') and not ''.join(n.itertext()).strip(): n.getparent().remove(n)
path=base/'outputs/01a1e315-a8a6-7603-993b-b4e7dc221c84/三API五方法全量审计.xlsx.inspect.ndjson'; scores=collections.defaultdict(list)
for line in path.open(encoding='utf8'):
 x=json.loads(line)
 if x.get('kind')=='table' and x.get('sheet')=='7410个组合':
  for r in x['values'][4:]:
   if r[0]=='GPT' and r[1]=='原版 OSWorld' and isinstance(r[5],(int,float)): scores[r[2]].append(r[5])
t=doc.add_table(rows=0,cols=3); t.style='Table Grid'
def add(vals,bold=False,merge=False,highlight=False):
 cells=t.add_row().cells
 if merge: cells[0].merge(cells[-1]); cells=[cells[0]]
 for c,v in zip(cells,vals):
  c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER; para=c.paragraphs[0]; para.alignment=WD_ALIGN_PARAGRAPH.CENTER; para.paragraph_format.space_after=Pt(1); para.paragraph_format.space_before=Pt(1)
  run=para.add_run(v); run.bold=bold; run.font.name='宋体'; run._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体'); run.font.size=Pt(10); run.font.color.rgb=RGBColor(0,0,0)
  if highlight:
   shd=OxmlElement('w:shd'); shd.set(qn('w:fill'),'FFFF00'); shd.set(qn('w:val'),'clear'); c._tc.get_or_add_tcPr().append(shd)
 t.rows[-1]._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
add(['API：gpt-6.1-sol    Benchmark：OSWorld Verified'],True,True); add(['Baseline','满分／有效','成功率'],True)
order=['VLAA-GUI','Agent S3','AFlow','ADAS','ZH_B']; best=max(sum(x==1 for x in scores[k])/len(scores[k]) for k in order)
for k in order:
 a=scores[k]; success=sum(x==1 for x in a); add([k,f'{success}/{len(a)}',f'{success/len(a)*100:.1f}%'],highlight=(success/len(a)==best))
add(['截至 2026-11-16 20:00；成功率＝满分数／有效评分题数'],merge=True)
out=p/'GLM_Gemini_GPT实验成功率_更新.docx'; doc.save(out)
print('tables',len(doc.tables)); print([(k,len(scores[k]),sum(x==1 for x in scores[k])) for k in order])
