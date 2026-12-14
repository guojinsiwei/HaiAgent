from pathlib import Path
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from hashlib import sha256
from lxml import etree as ET
from docx import Document
from docx.shared import Pt, RGBColor, Twips
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT as VA
import re,math

src = Path('C:/Users/54177/Desktop/中级实训日志.docx')
work = Path('tmp/training-log-20261213/layout')
work.mkdir(parents=True,exist_ok=True)
target = work / src.name
original = src.read_bytes()
assert sha256(original).hexdigest()=='d665f847e485cba541b5ccfc9b9535a36728e25da139ff8c37300ae635c7d596'
fig=Path('paper/delta-icml/figure-suite/figures/02-framework.png')
assert fig.with_suffix('.pdf').read_bytes()==Path('paper/delta-icml/source/semantic-exploration.pdf').read_bytes()
doc = Document(BytesIO(original))
b = doc.element.body
week='2026 年 12 月 7 日至 12 月 13 日'
start=b.index(next(p._p for p in doc.paragraphs if p.text==week))
assert len(b)-start==14
prev=[ET.tostring(n) for n in b[:start]]
oldrows=[[c.text for c in r.cells] for r in doc.tables[-2].rows]
names=[r.cells[0].text for r in doc.tables[-1].rows[1:]]
for el in list(b)[start:-1]: b.remove(el)
section=doc.sections[-1]
width=(section.page_width-section.left_margin-section.right_margin)//635
height=(section.page_height-section.top_margin-section.bottom_margin)/12700
navy='223F52'
teal='246C6B'
ink='191F22'
def prop(base,name,**attrs):
    e=OxmlElement('w:'+name)
    for key,val in attrs.items(): e.set(qn('w:'+key),str(val))
    base.append(e)
    return e

def run(p,msg,size=12,bold=False,color=ink,face='宋体',latin='Times New Roman'):
    r=p.add_run(msg)
    r.font.name=latin
    r.font.size=Pt(size)
    r.font.color.rgb=RGBColor.from_string(color)
    r.bold=bold
    r._r.rPr.rFonts.set(qn('w:eastAsia'),face)
    return r

def para(p,leading,pre=0,post=0,align=Align.LEFT,nextp=False):
    f=p.paragraph_format
    f.keep_with_next=nextp
    f.keep_together=True
    f.widow_control=False
    f.space_before=Pt(pre)
    f.space_after=Pt(post)
    f.line_spacing=Pt(leading) if leading else 1.0
    p.alignment=align
    pr=p._p.get_or_add_pPr()
    snap=OxmlElement('w:snapToGrid')
    snap.set(qn('w:val'),'0')
    pr.insert_element_before(snap,'w:spacing','w:ind','w:jc')
    return p

def title(msg,newpage=False,main=False,pre=0):
    p=para(doc.add_paragraph(),26 if main else 21,pre,8 if main else 5,nextp=True)
    if newpage:p.paragraph_format.page_break_before=True
    run(p,msg,15 if main else 13,True,navy if main else teal,'黑体','Arial')
    if main:
        borders=OxmlElement('w:pBdr')
        p._p.pPr.insert_element_before(borders,'w:snapToGrid','w:spacing')
        prop(borders,'bottom',val='single',color='8FB6BB',sz=8,space=3)
    return p

title(week,True,True)
title('进度')
copy=[
    '本周确定了 LongCLI 的第一项贡献，即基于结构化上下文的语义探索。同样执行了 12 步，智能体在仿真题中反复翻看源码，在模型恢复题中却已降低了误差。我们把任务目标、候选解法和终端反馈关联起来，让智能体根据实际进展判断该继续深入还是换条路线。',
    '第二项贡献聚焦 Harness 如何从历史任务中改进探索策略。一次对照中，Delta2 多做对了 1 道题，但 31 次规划都没用到新增的路线比较功能。为查清改动何时起作用，我们在 v5 中比较了连续重复读取 3 次和 5 次后复核的效果，v6 开始根据解题轨迹修改规则，并用同题对照筛选。',
    '主实验方案已定，覆盖五个模型系列、五个评测集和六种基线方法。各组使用相同的题目和单题预算，比较通过率与每题平均 Token 用量，另统计共同通过题的开销。英文论文框架已搭好，图 2 展示了单题内的路线选择和跨任务的策略更新。'
]
for msg in copy:
    p=para(doc.add_paragraph(),20,post=5,align=Align.JUSTIFY)
    p.paragraph_format.first_line_indent=Pt(24)
    run(p,msg)
p=para(doc.add_paragraph(),0,pre=5,post=3,align=Align.CENTER,nextp=True)
r=run(p,'',5)
shape=r.add_picture(str(fig),width=Twips(width-28))
shape._inline.docPr.set('descr','终端反馈形成结构化上下文，规划器、求解器与评审器协作完成任务。开发任务的配对结果用于修改和检验探索规则。')
shape._inline.docPr.set('name','论文图 2  语义探索框架')
rid=shape._inline.graphic.graphicData.pic.blipFill.blip.embed
image_part=doc.part.related_parts[rid].partname[1:]
p=para(doc.add_paragraph(),17,align=Align.CENTER)
run(p,'图 2　',10.5,True,teal,'黑体','Arial')
run(p,'上下文感知的语义探索与 Harness 自进化',10.5,False,navy)

def table(rows,sizes,groups=(),role=False):
    t=doc.add_table(rows=len(rows),cols=len(sizes))
    t.alignment=WD_TABLE_ALIGNMENT.CENTER
    t.autofit=False
    assert sum(sizes)==width
    pr=t._tbl.tblPr
    pr.find(qn('w:tblW')).set(qn('w:w'),str(width))
    pr.find(qn('w:tblW')).set(qn('w:type'),'dxa')
    bd=OxmlElement('w:tblBorders')
    pr.insert_element_before(bd,'w:tblLayout')
    for s in ('top','left','bottom','right','insideH','insideV'):
        prop(bd,s,val='single',sz=4,color='C9D9DC')
    pad=OxmlElement('w:tblCellMar')
    pr.insert_element_before(pad,'w:tblLook')
    for s,n in [('top',58),('left',108),('bottom',58),('right',108)]:prop(pad,s,w=n,type='dxa')
    for c,w in zip(t.columns,sizes):c.width=Twips(w)
    for i,row in enumerate(t.rows):
        pr=row._tr.get_or_add_trPr()
        prop(pr,'cantSplit')
        if i==0:prop(pr,'tblHeader')
        for c,w in zip(row.cells,sizes):c.width=Twips(w)
    for i,j in groups:
        if i!=j:t.cell(i,0).merge(t.cell(j,0))
    for i,row in enumerate(t.rows):
        g=next((k for k,(a,z) in enumerate(groups) if a<=i<=z),i)
        for j,c in enumerate(row.cells):
            if j==0 and not rows[i][0]:continue
            shading='D9E9EB' if not i else ('F0F6F7' if g%2==0 else 'FFFFFF')
            prop(c._tc.get_or_add_tcPr(),'shd',fill=shading,val='clear')
            c.vertical_alignment=VA.CENTER
            centered=(j==0 or j==2)
            p=para(c.paragraphs[0],16 if not role else 17,align=Align.CENTER if centered else Align.LEFT,
                nextp=(i==0 or role and i<len(rows)-1 or any(a<=i<z for a,z in groups)))
            run(p,rows[i][j],11,i==0,navy if (i==0 or j==0) else ink,
                '黑体' if i==0 else '宋体','Arial' if i==0 or j==2 else 'Times New Roman')
    return t

title('实验记录',True)
p=para(doc.add_paragraph(),17,post=8)
run(p,'Terminal-Bench 2.0　',10.5,True,navy)
run(p,'仅统计组内共同出分的题目，表中时间均为 12 月 13 日。',10.5,False,'485C64')
groups=[(1,3),(4,5),(6,7),(8,9),(10,11),(12,13),(14,16),(17,17)]
batches=['DeepSeek Flash','GPT-6.2-Sol（30 题）','GPT-6.2-Sol（8 题）','同一任务节点续做','关闭 Monitor\n18 时 47 分','v4 整题测试','v5 开发测试\n23 时 30 分','v6 首轮开发测试']
rows=[('评测批次','方法版本','通过数 / 有效题数')]
for k,(a,z) in enumerate(groups):
    for i in range(a,z+1):
        name=oldrows[i][1].replace('Delta2 固定 v2','Delta2 v2（固定策略）').replace('v5 重复读','v5 重复读取')
        score=oldrows[i][2].split(' 通过')[0]
        rows.append((batches[k] if i==a else '',name,score))
tab=table(rows,[3050,3710,width-6760],groups)
title('人员分工',pre=16)
roles=['改进探索策略，设计主实验，搭建论文框架并绘制图 2。','部署对照实验，排查运行故障，汇总评分和 Token 用量。','核对基线配置与配对题单，整理各版本的同题结果。']
table([('成员','分工'),*zip(names,roles)],[1490,width-1490],role=True)
XML='word/document.xml'
REL='word/_rels/document.xml.rels'
def serialize(el):
    return ET.tostring(el,encoding='UTF-8',xml_declaration=True,standalone=True)
with ZipFile(BytesIO(original)) as srczip,ZipFile(target,'w') as out:
    rel=ET.fromstring(srczip.read(REL))
    assert all(n.get('Id')!=rid for n in rel)
    ET.SubElement(rel,rel[0].tag,Id=rid,Type=doc.part.rels[rid].reltype,Target=doc.part.rels[rid].target_ref)
    assert image_part not in srczip.namelist()
    for ent in srczip.infolist():
        out.writestr(ent,serialize(doc.element) if ent.filename==XML else serialize(rel) if ent.filename==REL else srczip.read(ent))
    out.writestr(image_part,fig.read_bytes(),compress_type=ZIP_DEFLATED)

test=Document(target)
assert [ET.tostring(n) for n in test.element.body[:start]]==prev
assert ET.tostring(test.element.body[-1])==ET.tostring(Document(BytesIO(original)).element.body[-1])
assert len(test.inline_shapes)==4 and test.part.related_parts[rid].blob==fig.read_bytes()
assert len(test.tables[-2].rows)==18 and len(test.tables[-1].rows)==4
assert [r.cells[-1].text for r in test.tables[-2].rows]==[r[-1] for r in rows]
assert test.paragraphs[-4].text.startswith('图 2')
assert sum(p.paragraph_format.page_break_before is True for p in test.paragraphs[-10:])==2
with ZipFile(target) as result,ZipFile(BytesIO(original)) as old:
    assert result.testzip() is None
    assert all(old.read(n)==result.read(n) for n in old.namelist() if n not in (XML,REL))
    assert [dict(i.attrib) for i in ET.fromstring(old.read(REL))]==[dict(i.attrib) for i in ET.fromstring(result.read(REL))[:-1]]
print('image',image_part,shape.width.cm,shape.height.cm,'content height',height)
print('text chars',sum(len(p.text) for p in Document(BytesIO(original)).paragraphs[-9:-4]),sum(map(len,copy)))
print('new paragraphs',[(p.text[:15],len(p.text)) for p in test.paragraphs[-10:]])
print('verified',target,sha256(target.read_bytes()).hexdigest())
