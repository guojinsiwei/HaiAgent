from calculate import detail,agg,summary,here
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt,Cm,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.enum.table import WD_TABLE_ALIGNMENT as TA,WD_CELL_VERTICAL_ALIGNMENT as VA
from docx.enum.style import WD_STYLE_TYPE
from pathlib import Path
doc=Document(Path.home()/'Desktop'/'断点重跑实验汇报.docx')
for node in list(doc._element.body):
    if node.tag!=qn('w:sectPr'):
        doc._element.body.remove(node)
sec=doc.sections[0]
sec.left_margin=sec.right_margin=Cm(2.6)
sec.top_margin=Cm(2.9)
def elem(tag,**attr):
    e=OxmlElement('w:'+tag)
    for k,v in attr.items():e.set(qn('w:'+k),str(v))
    return e
def sty(name,sz,ht,above,below,bold=False,east="宋体"):
    s=doc.styles[name] if name in doc.styles else doc.styles.add_style(name,WD_STYLE_TYPE.PARAGRAPH)
    s.font.name="Times New Roman"; s.font.size=Pt(sz);s.font.color.rgb=RGBColor(0,0,0);s.font.bold=bold
    prop=s.element.get_or_add_rPr()
    for k in list(prop.rFonts.attrib):
        if 'theme' in k.lower():del prop.rFonts.attrib[k]
    prop.rFonts.set(qn("w:eastAsia"),east)
    pf=s.paragraph_format
    pf.space_before=Pt(above);pf.space_after=Pt(below);pf.line_spacing=Pt(ht);pf.keep_together=True
    pref=s.element.get_or_add_pPr()
    for x in ('snapToGrid','autoSpaceDE','autoSpaceDN'):
        if pref.find(qn('w:'+x)) is None:pref.append(elem(x,val=0))
sty("Title",18,28,0,18,True,"黑体")
sty("Heading 1",14,22,15,5,True,"黑体")
sty("正文简版",12,22,0,6)
sty("结果数值",11.5,17,0,0)
sty("列名",11.5,17,0,0,True,"黑体")
sty("题目划分",10.5,17,8,0)
def p(txt,style,align=AL.JUSTIFY):
    t=doc.add_paragraph(style=style)
    t.alignment=align
    for i,s in enumerate(txt.split('**')):
        if not s:continue
        r=t.add_run(s)
        if i%2:r.bold=True
    return t
hard=[r for r in detail if 2*sum(r[3:]) < 3*r[2]]
assert len(hard)==13 and summary(hard)==[107,16,14,9]
assert [z[2:] for z in hard if z[1].endswith('xarray-6599')]==[(9,6,3,3)]
assert [z[2:] for z in hard if z[1]=='circuit-fibsqrt']==[(5,2,0,0)]
p("断点重跑实验结果","Title",AL.CENTER)
t=doc.add_table(rows=0,cols=4)
t.alignment=TA.CENTER;t.autofit=False
widths=[3.98,3.94,3.94,3.94]
for c,w in zip(t.columns,widths):c.width=Cm(w)
pr=t._tbl.tblPr
tbw=pr.find(qn('w:tblW'));tbw.set(qn('w:type'),'dxa');tbw.set(qn('w:w'),str(Cm(sum(widths)).twips))
b=elem('tblBorders')
for side in ('top','bottom','left','right','insideH','insideV'):
    b.append(elem(side,val='single' if side in ('top','bottom') else 'nil',sz='9',color='000000'))
pr.append(b)
pad=elem('tblCellMar')
for k,v in [('left',30),('right',30),('top',100),('bottom',100)]:pad.append(elem(k,type='dxa',w=v))
pr.append(pad)
def add(label,values=None,rule=None):
    row=t.add_row()
    row._tr.get_or_add_trPr().append(elem('cantSplit'))
    strings=[label,'Delta v4','ReasoningBank','高熵探索'] if not values else [label]+[f'{x}/{values[0]}（{x/values[0]:.1%}）' for x in values[1:]]
    for j,(v,c) in enumerate(zip(strings,row.cells)):
        c.width=Cm(widths[j]);c.vertical_alignment=VA.CENTER
        q=c.paragraphs[0];q.style='结果数值' if values else '列名';q.alignment=AL.LEFT if not j else AL.CENTER
        r=q.add_run(v)
        if values and (j and values[j]==max(values[1:]) or j==0 and label.startswith('全部')):r.bold=True
        if rule:
            cb=elem('tcBorders');cb.append(elem(rule,val='single',sz='5',color='000000'));c._tc.get_or_add_tcPr().append(cb)
add('测试范围',rule='bottom')
for bench in ['SWE-Verified','TB2.1','AppWorld']:add(bench,agg[bench])
add('全部 20 题',summary(detail),'top')
add('其中难题 13 题',summary(hard))
p("表中为通过次数 / 重跑次数（通过率）。难题按本次三组合计通过率低于 50% 划分。","题目划分")
p("难题上的表现","Heading 1",AL.LEFT)
p("在 13 道难题的 107 组配对重跑中，**Delta v4 比高熵探索多通过 7 次，比 ReasoningBank 多通过 2 次**。","正文简版")
p("优势集中在两道题上。xarray-6599 重跑 9 次，Delta v4 通过 6 次，另两组各通过 3 次。电路题 circuit-fibsqrt 重跑 5 次，Delta v4 通过 2 次，另两组均未通过。","正文简版")
doc.core_properties.title="断点重跑实验结果"
doc.core_properties.subject="三组通过率与难题表现"
doc.core_properties.comments=""
path=here/'断点重跑实验结果（简版）.docx'
doc.save(path)
assert len(Document(path).tables[0].rows)==6
print(path,summary(hard))
