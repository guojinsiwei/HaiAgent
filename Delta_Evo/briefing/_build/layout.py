from pathlib import Path
import json
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH as A, WD_TAB_ALIGNMENT
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT as V
from docx.enum.style import WD_STYLE_TYPE
here=Path(__file__).resolve().parent
rec=json.loads((here/'evidence.json').read_text(encoding='utf-8'))
d=Document()
d.core_properties.title='上下文感知的语义探索与自进化'
d.core_properties.author='李泽昊'
d.core_properties.subject='Delta 近期探索策略实验与跨基准验证'
s=d.sections[0]
s.page_width=Inches(8.5)
s.page_height=Inches(11)
s.left_margin=s.right_margin=s.top_margin=s.bottom_margin=Inches(1)
s.header_distance=Inches(.48)
s.footer_distance=Inches(.5)
def el(tag,**a):
    v=OxmlElement('w:'+tag)
    for k,x in a.items():v.set(qn('w:'+k),str(x))
    return v
def font(u,sz=12,b=False,zh='宋体'):
    u.font.name='Times New Roman'
    u.font.size=Pt(sz); u.font.bold=b
    u.font.color.rgb=RGBColor(0,0,0)
    rpr=u._element.get_or_add_rPr()
    fonts=rpr.find(qn('w:rFonts'))
    for name in list(fonts.attrib):
        if 'theme' in name.lower():del fonts.attrib[name]
    fonts.set(qn('w:eastAsia'),zh)
    return u
def sty(name,size,b,pre,after,lead=1.12):
    t=d.styles[name] if name in d.styles else d.styles.add_style(name,WD_STYLE_TYPE.PARAGRAPH)
    if name!='Normal':t.base_style=d.styles['Normal']
    font(t,size,b,'黑体' if b else '宋体')
    pf=t.paragraph_format
    pf.space_before=Pt(pre);pf.space_after=Pt(after);pf.line_spacing=lead
    pf.keep_with_next=b;pf.widow_control=True
    t._element.get_or_add_pPr().append(el('snapToGrid',val=0))
    return t
sty('Normal',12,False,0,5)
sty('Title',19,True,0,9)
sty('Heading 1',14.5,True,7,4)
sty('表格文本',11,False,0,0,1.06)
sty('资料说明',10,False,4,2,1.08)
sty('页眉信息',10,False,0,0,1)
for key,ld in [('Normal',16),('Title',26),('Heading 1',20),('表格文本',14),('资料说明',13),('页眉信息',14)]:
    d.styles[key].paragraph_format.line_spacing=Pt(ld)
    pp=d.styles[key]._element.get_or_add_pPr()
    for bx in pp.findall(qn('w:pBdr')): pp.remove(bx)
d.styles['Title'].paragraph_format.space_after=Pt(7)
def rule(p,side,sz=5):
    bd=el('pBdr');bd.append(el(side,val='single',sz=sz,space=5,color='888888'))
    p._p.get_or_add_pPr().append(bd)
def meta(p,x,y):
    p.style='页眉信息'
    p.paragraph_format.tab_stops.add_tab_stop(Inches(6.49),WD_TAB_ALIGNMENT.RIGHT)
    p.add_run(x+'\t'+y)
h=s.header.paragraphs[0]
meta(h,'长程 CLI 智能体研究　　组会汇报','李泽昊　　2026 年 12 月 17 日')
rule(h,'bottom')
f=s.footer.paragraphs[0]
meta(f,'Delta 自进化研究进展','第 ')
f._p.append(el('fldSimple',instr='PAGE'))
f.add_run(' 页')
rule(f,'top')
def para(txt,lead='',kind='Normal'):
    p=d.add_paragraph(style=kind)
    if lead:font(p.add_run(lead+'　'),12,True,'黑体')
    p.add_run(txt)
    return p
def note(x):return para(x,kind='资料说明')
def title(x):return d.add_paragraph(x,style='Title')
def sub(x):return d.add_paragraph(x,style='Heading 1')
def table(data,widths,numeric=(),emph=(),pad=65,sz=11):
    assert abs(sum(widths)-6.50)<.001
    t=d.add_table(rows=0,cols=len(widths))
    t.autofit=False
    for col,w in zip(t.columns,widths):col.width=Inches(w)
    pr=t._tbl.tblPr
    margins=el('tblCellMar')
    for side,num in (('top',pad),('bottom',pad),('left',85),('right',85)):
        margins.append(el(side,w=num,type='dxa'))
    pr.append(margins)
    borders=el('tblBorders')
    for side,n in [('top',8),('bottom',7),('insideH',4)]:
        borders.append(el(side,val='single',sz=n,color='555555' if side!='insideH' else 'C4C4C4'))
    pr.append(borders)
    for i,items in enumerate(data):
        row=t.add_row()
        rp=row._tr.get_or_add_trPr()
        rp.append(el('cantSplit'))
        if not i:rp.append(el('tblHeader'))
        for j,(v,c,w) in enumerate(zip(items,row.cells,widths)):
            c.width=Inches(w)
            c.vertical_alignment=V.CENTER
            if not i:c._tc.get_or_add_tcPr().append(el('shd',fill='EFEFEF'))
            p=c.paragraphs[0];p.style='表格文本'
            if j in numeric:p.alignment=A.RIGHT
            font(p.add_run(v),sz,not i or i in emph,'黑体' if not i or i in emph else '宋体')
    return t
def totals(rows):
    v=[sum(r[g][1] for r in rows) for g in (1,2)]
    return [f'{n/10000:,.1f}' for n in v]+[f'{100*(1-v[1]/v[0]):.1f}%']
