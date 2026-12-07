from docx import Document
from docx.oxml.ns import qn
from pathlib import Path
p=Path(r'C:\Users\54177\Documents\ChatGPT\mcts\reports'); d=Document(p/'GLM_Gemini_GPT实验成功率.docx')
for t in list(d.tables):
 title=t.cell(0,0).text
 if '旧 OS2' in title or 'MiniWoB++' in title:
  elem=t._element; nxt=elem.getnext(); elem.getparent().remove(elem)
  if nxt is not None and nxt.tag==qn('w:p') and not ''.join(nxt.itertext()).strip(): nxt.getparent().remove(nxt)
  continue
 grid=t._tbl.tblGrid; cols=grid.gridCol_lst; widths=[int(x.get(qn('w:w'))) for x in cols]; total=sum(widths); new=[round(total/3),round(total/3)]; new.append(total-sum(new))
 grid.remove(cols[-1])
 for col,w in zip(grid.gridCol_lst,new): col.set(qn('w:w'),str(w))
 for tr in t._tbl.tr_lst:
  cells=tr.tc_lst
  for tc in list(cells):
   span=tc.tcPr.gridSpan if tc.tcPr is not None else None
   if span is not None and int(span.val)==4:
    span.val=3
    if tc.tcPr.tcW is not None: tc.tcPr.tcW.w=total
   elif len(cells)==4 and tc is cells[-1]: tr.remove(tc)
  if len(cells)==4:
   for tc,w in zip(tr.tc_lst,new):
    if tc.tcPr.tcW is not None: tc.tcPr.tcW.w=w
out=p/'GLM_Gemini_GPT实验成功率_修订.docx'; d.save(out)
check=Document(out); assert len(check.tables)==9
for t in check.tables:
 assert len(t.columns)==3
 assert '有效覆盖率' not in '\n'.join(c.text for r in t.rows for c in r.cells)
 assert '旧 OS2' not in t.cell(0,0).text and 'MiniWoB++' not in t.cell(0,0).text
print('Verified tables:',len(check.tables))

