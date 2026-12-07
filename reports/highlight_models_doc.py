from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pathlib import Path
p=Path(r'C:\Users\54177\Documents\ChatGPT\mcts\reports'); d=Document(p/'GLM_Gemini_GPT实验成功率_修订.docx')
for t in d.tables:
 scores=[]
 for row in t.rows[2:-1]:
  v=row.cells[2].text.strip().replace(' ','')
  if v.endswith('%'):
   try: scores.append((float(v[:-1]),row))
   except ValueError: pass
 if not scores: continue
 best=max(s for s,r in scores)
 for score,row in scores:
  if score==best:
   for c in row.cells:
    pr=c._tc.get_or_add_tcPr(); shd=pr.find(qn('w:shd'))
    if shd is None: shd=OxmlElement('w:shd'); pr.append(shd)
    shd.set(qn('w:fill'),'FFFF00'); shd.set(qn('w:val'),'clear')
out=p/'GLM_Gemini_GPT实验成功率_标黄.docx'; d.save(out)
print('tables',len(d.tables),'highlighted',sum(1 for t in d.tables for row in t.rows if any(c._tc.tcPr.find(qn('w:shd')) is not None for c in row.cells)))
