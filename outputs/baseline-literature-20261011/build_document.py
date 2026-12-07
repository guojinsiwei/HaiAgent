from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import json
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.table import Table

ROOT = Path(__file__).resolve().parent
SOURCE = Path('C:/Users/54177/Desktop/paper中的baseline.docx')
OUT = ROOT / '2026年记忆管理与探索baseline论文汇总.docx'
EXPECTED = 'd9e1642e96fe6440c77c2b5d55467826bb984238315ec88dfc701569e09cb89d'
assert sha256(SOURCE.read_bytes()).hexdigest() == EXPECTED
data = json.loads((ROOT/'research.json').read_text(encoding='utf-8'))
doc = Document(SOURCE)
pattern = deepcopy(doc.tables[0]._tbl)
body = doc._element.body
for child in list(body):
    if child.tag != qn('w:sectPr'):
        body.remove(child)

BLACK = RGBColor.from_string('000000')

def style_font(style, size, bold=False, east='宋体', latin='Times New Roman'):
    style.font.name = latin
    style.font.size = Pt(size)
    style.font.color.rgb = BLACK
    style.font.bold = bold
    rp = style.element.get_or_add_rPr()
    rf = rp.find(qn('w:rFonts'))
    if rf is None:
        rf = OxmlElement('w:rFonts'); rp.insert(0, rf)
    for key, value in [('ascii',latin),('hAnsi',latin),('eastAsia',east),('cs',latin)]:
        rf.set(qn('w:'+key),value)
    for key in ['asciiTheme','hAnsiTheme','eastAsiaTheme','cstheme']:
        rf.attrib.pop(qn('w:'+key), None)

for style in doc.styles:
    if style.type in (WD_STYLE_TYPE.PARAGRAPH, WD_STYLE_TYPE.CHARACTER):
        style.font.color.rgb = BLACK
        for color in style.element.findall('.//'+qn('w:color')):
            color.attrib.clear(); color.set(qn('w:val'),'000000')

for name in ['Title','Subtitle','Heading 1','Heading 2','Caption']:
    if name not in doc.styles:
        doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
for name in ['Body Note','Table Body','Table Header']:
    if name not in doc.styles:
        doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)

style_font(doc.styles['Normal'],11)
normal = doc.styles['Normal'].paragraph_format
normal.space_before = Pt(0); normal.space_after=Pt(5)
normal.line_spacing = 1.2
normal.first_line_indent = Cm(0)
normal.widow_control = True
style_font(doc.styles['Title'],20,True,'黑体','Arial')
doc.styles['Title'].paragraph_format.space_after=Pt(8)
doc.styles['Title'].paragraph_format.line_spacing=1.1
style_font(doc.styles['Subtitle'],11,False)
doc.styles['Subtitle'].paragraph_format.space_after=Pt(12)
for name,size in [('Heading 1',15),('Heading 2',11.5)]:
    style_font(doc.styles[name],size,True,'黑体','Arial')
    pf=doc.styles[name].paragraph_format
    pf.space_before=Pt(10 if name=='Heading 2' else 0)
    pf.space_after=Pt(7)
    pf.keep_with_next=True
    pf.line_spacing=1.15
style_font(doc.styles['Body Note'],9.5)
doc.styles['Body Note'].paragraph_format.space_after=Pt(5)
doc.styles['Body Note'].paragraph_format.line_spacing=1.15
for name in ['Table Body','Table Header']:
    style_font(doc.styles[name],10.5,name=='Table Header')
    pf=doc.styles[name].paragraph_format
    pf.space_before=Pt(0); pf.space_after=Pt(0); pf.line_spacing=1.18
    pf.keep_with_next=False; pf.widow_control=True
    snap = OxmlElement('w:snapToGrid')
    snap.set(qn('w:val'),'0')
    doc.styles[name].element.get_or_add_pPr().append(snap)
for name in ['Hyperlink','FollowedHyperlink']:
    if name not in doc.styles: doc.styles.add_style(name,WD_STYLE_TYPE.CHARACTER)
    style_font(doc.styles[name],11)
    doc.styles[name].font.underline=True

def runfont(run, size=None, bold=None, east='宋体',latin='Times New Roman'):
    run.font.name=latin; run.font.color.rgb=BLACK
    if size is not None: run.font.size=Pt(size)
    if bold is not None: run.bold=bold
    rf=run._element.get_or_add_rPr().rFonts
    rf.set(qn('w:eastAsia'),east)
    return run

def ptext(text='',style=None):
    p=doc.add_paragraph(style=style)
    if text: runfont(p.add_run(text))
    return p

def field(label, text, style=None):
    p=ptext(style=style)
    runfont(p.add_run(label+'  '),bold=True)
    runfont(p.add_run(text))
    return p

def link(p,label,url,size=10.5):
    h=OxmlElement('w:hyperlink')
    h.set(qn('r:id'),p.part.relate_to(url,RT.HYPERLINK,is_external=True))
    r=OxmlElement('w:r'); rp=OxmlElement('w:rPr')
    rf=OxmlElement('w:rFonts')
    for k,v in [('ascii','Times New Roman'),('hAnsi','Times New Roman'),('eastAsia','宋体')]:
        rf.set(qn('w:'+k),v)
    rp.append(rf)
    c=OxmlElement('w:color'); c.set(qn('w:val'),'000000'); rp.append(c)
    s=OxmlElement('w:sz'); s.set(qn('w:val'),str(round(size*2))); rp.append(s)
    u=OxmlElement('w:u'); u.set(qn('w:val'),'single'); rp.append(u)
    r.append(rp); t=OxmlElement('w:t'); t.text=label; r.append(t); h.append(r); p._p.append(h)

def clear_cell(cell):
    for ch in list(cell._tc):
        if ch.tag!=qn('w:tcPr'): cell._tc.remove(ch)
    cell._tc.append(OxmlElement('w:p'))

def configure_table(table,widths):
    table.alignment=WD_TABLE_ALIGNMENT.CENTER
    table.autofit=False
    pr=table._tbl.tblPr
    for n in ['tblBorders','tblCellMar','tblCellSpacing','shd','tblInd']:
        old=pr.find(qn('w:'+n))
        if old is not None: pr.remove(old)
    tw=pr.find(qn('w:tblW'))
    if tw is None: tw=OxmlElement('w:tblW'); pr.append(tw)
    tw.set(qn('w:w'),str(round(sum(widths)*567))); tw.set(qn('w:type'),'dxa')
    borders=OxmlElement('w:tblBorders')
    for side in ['top','left','bottom','right','insideH','insideV']:
        e=OxmlElement('w:'+side)
        for k,v in [('val','single'),('sz','6'),('color','000000')]: e.set(qn('w:'+k),v)
        borders.append(e)
    pr.append(borders)
    mar=OxmlElement('w:tblCellMar')
    for side,value in [('top',75),('left',90),('bottom',75),('right',90)]:
        e=OxmlElement('w:'+side); e.set(qn('w:w'),str(value)); e.set(qn('w:type'),'dxa'); mar.append(e)
    pr.append(mar)
    for col,w in zip(table.columns,widths): col.width=Cm(w)
    for row in table.rows:
        trpr=row._tr.get_or_add_trPr()
        for h in list(trpr.findall(qn('w:trHeight'))): trpr.remove(h)
        if trpr.find(qn('w:cantSplit')) is None: trpr.append(OxmlElement('w:cantSplit'))
        for cell,w in zip(row.cells,widths):
            cell.width=Cm(w); cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cp=cell._tc.get_or_add_tcPr()
            for n in ['tcBorders','shd','tcMar']:
                for old in list(cp.findall(qn('w:'+n))): cp.remove(old)
            cb=OxmlElement('w:tcBorders')
            for side in ['top','left','bottom','right']:
                edge=OxmlElement('w:'+side)
                for k,v in [('val','single'),('sz','6'),('color','000000')]:
                    edge.set(qn('w:'+k),v)
                cb.append(edge)
            cp.append(cb)
            sh=OxmlElement('w:shd'); sh.set(qn('w:val'),'clear'); sh.set(qn('w:fill'),'FFFFFF'); cp.append(sh)
            for p in cell.paragraphs:
                p.style=doc.styles['Table Body']
                p.paragraph_format.keep_with_next=False
    header=table.rows[0]._tr.get_or_add_trPr()
    if header.find(qn('w:tblHeader')) is None: header.append(OxmlElement('w:tblHeader'))

def table_cell(cell,text,header=False,center=False,bold=False):
    clear_cell(cell)
    p=cell.paragraphs[0]
    p.style=doc.styles['Table Header' if header else 'Table Body']
    p.alignment=WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
    runfont(p.add_run(text),10.5,bold or header)

def benchmark_table(keys):
    el=deepcopy(pattern)
    for row in list(el.findall(qn('w:tr'))): el.remove(row)
    body.insert(len(body)-1,el)
    table=Table(el,doc._body)
    for _ in range(len(keys)+1): table.add_row()
    configure_table(table,[3.45,9.15,2.05])
    for i,label in enumerate(['Benchmark 名称','简单描述','链接']):
        table_cell(table.rows[0].cells[i],label,True,True)
    for row,key in zip(table.rows[1:],keys):
        name,desc,url,label=data['benchmarks'][key]
        table_cell(row.cells[0],name.replace('LifelongAgentBench','Lifelong\nAgentBench'),bold=True)
        table_cell(row.cells[1],desc)
        table_cell(row.cells[2],'',center=True)
        link(row.cells[2].paragraphs[0],label.replace('数据与设置','数据设置'),url)
    return table

doc.core_properties.title='2026年记忆管理与探索baseline论文汇总'
doc.core_properties.subject='2026年A类主会论文与实验benchmark'
doc.core_properties.author=''
doc.core_properties.last_modified_by=''

ptext('2026年记忆管理与探索论文','Title')
ptext('Baseline 候选与 benchmark 汇总','Subtitle')
ptext('收录 10 篇 2026 年 A 类主会论文，其中 7 篇已发表，3 篇已进入 NeurIPS 2026 官方清单。重点关注长程 agent 的经验复用、探索利用、记忆维护与上下文压缩，保留并更新 TACO 原有 benchmark 表。')
field('核验日期','2026 年 10 月 11 日','Body Note')
field('时间口径','“会议年月”指举办时间，不是 arXiv 首次上传时间；NeurIPS 的 2026 年 12 月仍为计划会期。ICML 2026 会议在 7 月举行，PMLR 第 306 卷于 9 月 29 日出版。','Body Note')

doc.add_heading('论文总览',level=2)
t=doc.add_table(rows=11,cols=5)
configure_table(t,[1.0,3.15,3.0,1.7,5.8])
for i,label in enumerate(['序','方法','2026 年会期','状态','主要机制']): table_cell(t.rows[0].cells[i],label,True,True)
for index,item in enumerate(data['papers'],1):
    meet=item['conference'].split()[0]
    month='4' if meet=='ICLR' else '7' if meet=='ICML' else '12'
    values=[str(index),item['name']+('\n原名 ProcMEM' if item.get('alias') else ''),meet+' '+month+'月',item['status'],item['topic']]
    for j,value in enumerate(values): table_cell(t.rows[index].cells[j],value,center=j in [0,2,3],bold=j==1)

doc.add_heading('用于当前实验的选择提示',level=2)
ptext('优先考察 ReasoningBank、AdaMEM 的无训练版、PlugMem、ACE 的无标签版与 TACO。ACON 需准备离线配对轨迹；Skill-Pro、MemRL 依赖奖励或优势估计，MemSkill 需要训练控制器。后几类若移除这些机制，应明确标为适配版。','Body Note')
ptext('所有对照应统一底层模型、可见观察、预算与记忆边界；不得在任务执行中读取官方成败、隐藏测试或真值答案。不同论文的原始 benchmark 成绩不能直接横向排名。','Body Note')
p=ptext(style='Body Note'); runfont(p.add_run('会议与级别依据  '),bold=True)
for i,(label,url) in enumerate([
    ('CCF 目录第57页','https://dengpingfan.github.io/papers/CCF-Recommend-2026.pdf'),
    ('ICLR 会期','https://iclr.cc/Conferences/2026/Dates'),
    ('ICML 论文集','https://proceedings.mlr.press/v306/'),
    ('NeurIPS 清单','https://neurips.cc/Downloads/2026')]):
    if i: runfont(p.add_run('  /  '),9.5)
    link(p,label,url,9.5)

for index,item in enumerate(data['papers'],1):
    doc.add_page_break()
    heading=doc.add_heading(str(index)+'  '+item['name']+('  原名 ProcMEM' if item.get('alias') else ''),level=1)
    field('论文',item['title'])
    p=ptext(); runfont(p.add_run('论文链接  '),bold=True)
    link(p,'论文全文',item['paper'])
    runfont(p.add_run('   /   ')); link(p,'会议记录',item['evidence'])
    runfont(p.add_run('   /   ')); link(p,'版本记录' if item['name']=='Skill-Pro' else '作者代码',item['code'])
    field('会议与状态',item['conference']+'  ·  CCF A 类  ·  '+item['status'])
    field('会议年月',item['date'])
    field('一句话方法',item['method'])
    field('与当前方法的相似性',item['similar'],'Body Note')
    field('复现注意',item['adapt'],'Body Note')
    doc.add_heading('所测 benchmark',level=2)
    ptext(item['scope'],'Body Note')
    benchmark_table(item['bench'])
    p=ptext(style='Body Note'); p.paragraph_format.space_before=Pt(7)
    runfont(p.add_run('实验依据  '),9.5,True)
    link(p,item['section'],item['text'],9.5)
    if item.get('note'): ptext(item['note'],'Body Note')

# Remove theme colors/direct colored style residue and title borders everywhere.
for root in [doc._element,doc.styles.element]:
    for color in root.findall('.//'+qn('w:color')):
        color.attrib.clear(); color.set(qn('w:val'),'000000')
    for border in root.findall('.//'+qn('w:pBdr')):
        border.getparent().remove(border)
    for shade in root.findall('.//'+qn('w:shd')):
        shade.attrib.clear(); shade.set(qn('w:val'),'clear'); shade.set(qn('w:fill'),'FFFFFF')

doc.save(OUT)
# Preserve all original opaque package parts byte-for-byte after object-model authoring.
editable={'word/document.xml','word/_rels/document.xml.rels','word/styles.xml','word/settings.xml','docProps/core.xml','[Content_Types].xml'}
with ZipFile(SOURCE) as z:
    original={name:z.read(name) for name in z.namelist() if not name.endswith('/')}
with ZipFile(OUT) as z:
    generated={name:z.read(name) for name in z.namelist() if not name.endswith('/')}
for name,blob in original.items():
    if name not in editable: generated[name]=blob
with ZipFile(OUT,'w',ZIP_DEFLATED) as z:
    for name,blob in generated.items(): z.writestr(name,blob)
inventory={name:{'size':len(blob),'sha256':sha256(blob).hexdigest(),'role':'editable' if name in editable else 'preserve-only'} for name,blob in original.items()}
(ROOT/'source-package-inventory.json').write_text(json.dumps(inventory,ensure_ascii=False,indent=2),encoding='utf-8')
assert sha256(SOURCE.read_bytes()).hexdigest()==EXPECTED
with ZipFile(OUT) as z:
    assert all(z.read(name)==blob for name,blob in original.items() if name not in editable)
d2=Document(OUT)
assert len(d2.tables)==11
assert len(d2.sections)==1
assert len([r for r in d2.part.rels.values() if r.reltype==RT.HYPERLINK])>=40
assert len(d2.tables[-1].rows)==7
assert len(d2._element.findall('.//'+qn('w:instrText')))==0
print(OUT)
print('Papers:',len(data['papers']),'Benchmark rows:',sum(len(x['bench']) for x in data['papers']))
print('Hyperlinks:',len([r for r in d2.part.rels.values() if r.reltype==RT.HYPERLINK]))
