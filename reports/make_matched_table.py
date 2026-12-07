import json,collections
from pathlib import Path
from docx import Document
from docx.shared import Cm,Pt,RGBColor
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
root=Path(r'C:\Users\54177\Documents\ChatGPT\mcts'); path=root/'outputs/01a1e315-a8a6-7603-993b-b4e7dc221c84/三API五方法全量审计.xlsx.inspect.ndjson'
data=collections.defaultdict(lambda:collections.defaultdict(dict))
for line in path.open(encoding='utf8'):
 x=json.loads(line)
 if x.get('kind')=='table' and x.get('sheet')=='7410个组合':
  for r in x['values'][4:]:
   if isinstance(r[5],(int,float)) and r[0] in ('GLM','GPT','Gemini'): data[(r[0],r[1])][r[2]][r[3]]=r[5]
d=Document(); s=d.sections[0]; s.orientation=WD_ORIENT.LANDSCAPE; s.page_width=Cm(29.7); s.page_height=Cm(21); s.left_margin=s.right_margin=Cm(1.5); s.top_margin=s.bottom_margin=Cm(1.7)
style=d.styles['Normal']; style.font.name='Times New Roman'; style._element.rPr.rFonts.set(qn('w:eastAsia'),'宋体'); style.font.size=Pt(10)
t=d.add_table(rows=0,cols=8); t.alignment=WD_TABLE_ALIGNMENT.CENTER; t.autofit=False
widths=[2.5,3.7,1.8,3.7,3.7,3.7,3.7,3.7]
for col,w in zip(t.columns,widths): col.width=Cm(w)
def add(vals, bold=False, merge=False):
 cells=t.add_row().cells
 if merge: cells[0].merge(cells[-1]); cells=[cells[0]]
 for i,(c,v) in enumerate(zip(cells,vals)):
  if not merge: c.width=Cm(widths[i])
  c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER; p=c.paragraphs[0]; p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_before=Pt(3); p.paragraph_format.space_after=Pt(3)
  run=p.add_run(v); run.bold=bold; run.font.color.rgb=RGBColor(0,0,0)
 t.rows[-1]._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
 return cells
add(['各 API 与方法在共同有效题目上的成功率'],True,True)
add(['API','Benchmark','共同题数','VLAA-GUI','Agent S3','AFlow','ADAS','ZH_B'],True)
methods=['VLAA-GUI','Agent S3','AFlow','ADAS','ZH_B']
for api in ['GLM','Gemini','GPT']:
 for bench in ['WebGames','VAB','原版 OSWorld']:
  groups=data[(api,bench)]; common=set.intersection(*(set(v) for v in groups.values())) if groups else set(); n=len(common); counts={m:sum(v[k]==1 for k in common) for m,v in groups.items()}; best=max(counts.values()) if n and counts else None
  vals=[('—' if not n or m not in groups else f'{counts[m]/n*100:.1f}%\n({counts[m]}/{n})') for m in methods]
  cells=add([api,'OSWorld Verified' if bench=='原版 OSWorld' else ('VAB WebArena-Lite' if bench=='VAB' else bench),str(n)]+vals)
  for i,m in enumerate(methods):
   if best is not None and m in counts and counts[m]==best:
    shd=OxmlElement('w:shd'); shd.set(qn('w:val'),'clear'); shd.set(qn('w:fill'),'FFFF00'); cells[i+3]._tc.get_or_add_tcPr().append(shd)
add(['单元格为成功率（满分题数／共同题数）；黄色标出该行并列最高结果；— 表示无法比较。'],merge=True)
add(['共同题为该 API、基准下参与比较的方法均取得有效分数的题；正常零分和部分分均纳入。'],merge=True)
add(['GLM 的 VAB 和 OSWorld Verified 仅有 VLAA-GUI、Agent S3、ZH_B 参与比较。'],merge=True)
add(['Gemini 包含 3 Flash 与 3.8 Flash 的混合记录；数据截至 2026-11-16 20:00（北京时间）。'],merge=True)
borders=OxmlElement('w:tblBorders')
for edge in ('top','left','bottom','right','insideH','insideV'):
 e=OxmlElement('w:'+edge); e.set(qn('w:val'),'single' if edge in ('top','bottom') else 'nil'); e.set(qn('w:sz'),'10'); e.set(qn('w:color'),'000000'); borders.append(e)
t._tbl.tblPr.append(borders)
for idx in (1,10):
 for c in t.rows[idx].cells:
  b=OxmlElement('w:tcBorders'); e=OxmlElement('w:bottom'); e.set(qn('w:val'),'single'); e.set(qn('w:sz'),'6'); e.set(qn('w:color'),'000000'); b.append(e); c._tc.get_or_add_tcPr().append(b)
out=root/'reports/共同题目成功率_论文汇总表.docx'; d.save(out); print('saved',len(t.rows),'rows')
