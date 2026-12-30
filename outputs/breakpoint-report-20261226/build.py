from calculate import *
from docx import Document
from docx.shared import Pt,Cm,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.enum.table import WD_TABLE_ALIGNMENT as TA, WD_CELL_VERTICAL_ALIGNMENT as VA, WD_ROW_HEIGHT_RULE as HR
doc=Document()
sec=doc.sections[0]
sec.page_width=Cm(21);sec.page_height=Cm(29.7)
sec.left_margin=sec.right_margin=Cm(2.55)
sec.top_margin=Cm(2.16);sec.bottom_margin=Cm(2.05)
sec.header_distance=sec.footer_distance=Cm(.95)
def el(n,**kw):
    x=OxmlElement("w:"+n)
    for k,v in kw.items():x.set(qn('w:'+k),str(v))
    return x
def font(f,east,size,bold=False):
    f.font.name='Times New Roman'
    f.font.size=Pt(size)
    f.font.bold=bold
    f.font.color.rgb=RGBColor.from_string('000000')
    r=f._element.get_or_add_rPr()
    fonts=r.rFonts
    for k in list(fonts.attrib):
        if 'theme' in k.lower():del fonts.attrib[k]
    fonts.set(qn('w:eastAsia'),east)
    r.append(el('lang',val='en-US',eastAsia='zh-CN'))
def style(name,size,line,after,bold=False,east='宋体',before=0):
    s=doc.styles[name] if name in doc.styles else doc.styles.add_style(name,WD_STYLE_TYPE.PARAGRAPH)
    font(s,east,size,bold)
    pf=s.paragraph_format
    pf.line_spacing=Pt(line);pf.space_before=Pt(before);pf.space_after=Pt(after)
    pf.alignment=AL.JUSTIFY;pf.keep_together=True;pf.widow_control=True
    props=s.element.get_or_add_pPr()
    for key in ('autoSpaceDE','autoSpaceDN','snapToGrid'):props.append(el(key,val='0'))
    for b in props.xpath('./w:pBdr/*'):b.set(qn('w:val'),'nil')
    return s
style('Normal',11.5,18.7,7)
style('Title',17,25,12,True,'黑体')
style('Heading 1',14,21,6,True,'黑体')
style('说明',10.3,15.6,5)
style('数据',10.3,13.9,0)
style('汇总',10.3,14.4,0,True)
style('表头',10.3,14.8,0,True,'黑体')
def p(text,name='Normal',start=False):
    q=doc.add_paragraph(style=name)
    if start:q.paragraph_format.page_break_before=True
    if name in ('Title','Heading 1'):q.alignment=AL.LEFT
    for i,s in enumerate(text.split('**')):
        r=q.add_run(s)
        if i%2:r.bold=True
    return q
p('从同一失败断点重跑，智能体会尝试不同的解法吗？','Title')
p('在 xarray-4687 中，两个数组经过条件选择后丢失了属性。从同一断点出发，Delta v4 发现函数不接受保留属性的参数。ReasoningBank 调换数组顺序，属性仍然丢失。高温组打开全局开关，属性恢复了。这一轮只有 Delta 通过官方测试，但汇总该题的 9 次重跑，三组都通过了 3 次。')
p('通过率相同，探索过程却可能很不同。我们从 SWE-Verified、TB2.1 和 AppWorld 的失败轨迹中选出 20 个断点，恢复工作区和可见记录，新建会话继续解题。三组使用同一模型和工具，分别采用上下文感知的语义探索、检索一条异题经验和高温独立采样。每题每组重跑 5 或 10 次，共获得 146 组完整对照，计 438 条轨迹。')
p('**怎样判断两次探索是否不同？** 在 SWE-Verified 的 97 组对照中，我们把每组截到三方都执行过的步数，最多看前 12 步。只记录第一次能排除某种解释、定位未知异常或验证具体行为的执行结果。换几条命令反复检查同一个原因，只算一个方向。主动改变输入或条件来区分可能的原因，记为主动检验。')
p('在这 97 组对照中，Delta、ReasoningBank 和高温组分别有 76、85、75 次获得新线索。按题去重后，三组首条线索覆盖了 32、39、32 个诊断方向。**Delta 和高温组覆盖的方向一样多，但 Delta 更常主动检验假设**，分别为 44 次和 33 次。经验组最多，达到 52 次。')
p('如果从同一断点出发重跑两次，有多大机会主动检验两个不同的解释？将每种方法在各断点的重跑两两配对，得到 423 对。Delta、ReasoningBank 和高温组满足这一条件的比例分别为 **16.3%、21.5% 和 7.1%**。限定两次都进行了主动检验后，三组检验方向不同的比例在 65% 至 74% 之间。')
p('**哪种方法更常通过测试？** 在 146 组对照中，Delta 通过 54 次，ReasoningBank 通过 48 次，高温组通过 39 次。Delta 和经验组各有 13 题至少通过一次。逐题比较，Delta 在 4 题上通过次数更多，3 题更少，13 题持平。其中 pytest-7324 和 xarray-6599 贡献了 7 次净领先。去掉这两题，两组分别通过 39 次和 40 次。')
p('以 TB2.1 的两道题为例。电路题中，Delta 把小于 3 的输入单独处理，并用边界值和随机输入验证，5 次中通过 2 次，另两组都未通过。文本编辑题中，Delta 多次确认输出表格一致，却漏掉了宏的格式限制。ReasoningBank 同时核对按键长度和完整输出，5 次中通过 4 次，Delta 通过 2 次。')
p('经验组也能提出多种解释，这批数据不支持经验普遍压缩搜索空间的判断。下一步将检验**上下文感知的语义探索**能否减少关键约束的遗漏。具体做法是在同一断点固定模型、温度和工具步数，只改变规划器能否看到任务要求与已验证结果的对照，比较遗漏次数和最终通过率。')

p('逐断点结果与统计口径','Heading 1',True)
p('每行对应一条历史失败轨迹的断点。配对数为三组均取得官方分数的重复次数，后三列为各自的通过次数。同一编号匹配相同起点，三组独立采样。','说明')
tab=doc.add_table(rows=0,cols=5)
tab.alignment=TA.CENTER;tab.autofit=False
widths=[6.25,1.9,2.15,3.38,2.22]
for j,v in enumerate(widths):tab.columns[j].width=Cm(v)
pr=tab._tbl.tblPr
w=pr.find(qn('w:tblW'));w.set(qn('w:type'),'dxa');w.set(qn('w:w'),str(int(Cm(sum(widths)).twips)))
mar=el('tblCellMar')
for side,v in [('top',12),('bottom',12),('left',85),('right',85)]:mar.append(el(side,w=v,type='dxa'))
pr.append(mar)
borders=el('tblBorders')
for side in ['top','bottom','left','right','insideH','insideV']:
    borders.append(el(side,val='single' if side in ['top','bottom','insideH'] else 'nil',sz='7' if side!='insideH' else '3',color='666666' if side!='insideH'else 'DCDCDC'))
pr.append(borders)
def tr(data,kind='数据',fill=None):
    row=tab.add_row();props=row._tr.get_or_add_trPr()
    props.append(el('cantSplit'))
    if kind=='表头':props.append(el('tblHeader'))
    for k,(cell,val)in enumerate(zip(row.cells,data)):
        cell.width=Cm(widths[k]);cell.vertical_alignment=VA.CENTER
        cp=cell._tc.get_or_add_tcPr()
        if fill:cp.append(el('shd',fill=fill,val="clear"))
        para=cell.paragraphs[0];para.style=kind
        para.alignment=AL.LEFT if not k else AL.RIGHT
        para.add_run(str(val))
    return row
tr(['基准及断点','配对数','Delta v4','ReasoningBank','高温组'],'表头','E0E5E8')
for b in ('SWE-Verified','TB2.1','AppWorld'):
    nameshort='SWE-Verified' if b=='SWE-Verified'else b
    tr([nameshort+' 合计',*agg[b]],'汇总','EFF2F4')
    for _,name,num,*values in [z for z in detail if z[0]==b]:
        short=name.split('__')[-1]
        tr(['   '+short,num,*values])
tr(['合计',*summary(detail)],'汇总','E0E5E8')
q=p('**比较口径**　按续跑次数计算，三组通过率依次为 37.0%、32.9%、26.7%。每个断点等权时为 45.5%、41.6%、33.1%。AppWorld 的 5 个断点都在首次有效写入前，其中 4 个卡在导入阶段，结果主要反映从这类障碍中恢复的能力。','说明')
q.paragraph_format.space_before=Pt(7)
p('**实验设置**　统一使用 DSH 0.2.0-rc.2 和 DeepSeek 官方 deepseek-flash，关闭思考，每轮采样一次。Delta 与经验组温度 1.2，高温组 1.3，辅助角色 0.3。对照反映整套策略的差异，无法单独归因于温度。每条上限 200 轮、400 次请求、600 次工具调用、2 小时。请求和返回的模型名一致，后端指纹相同，具体版本未披露。','说明')
p('**配对与隔离**　SWE 每题各跑 10 次，其余每题各跑 5 次。剔除 4 个缺分编号。两道曾暴露新版源码的 xarray 题采用隔离重跑结果。部分 AppWorld 轨迹读取了自身运行配置，未发现取得隐藏答案的证据。','说明')
p('**语义标注**　隐藏方法、得分与内部规划后，由模型单次标注首条线索。423 对组合共享轨迹，来自 10 个断点。两次都主动检验时，方向不同的比例依次为 69/100、91/123、30/46。','说明')
p('**数据来源**　2026 年 12 月 24—25 日配对表（paired-100.csv、fork-audit-1225/paired.csv）及匿名轨迹标注（exploration-20261225/branches.csv）。','说明')
doc.core_properties.title="同一失败断点下的语义探索与任务恢复"
doc.core_properties.subject="Delta v4、ReasoningBank 与高温独立采样的断点续跑对照"
doc.core_properties.author="李泽昊"
doc.core_properties.comments=""
doc.save(here/'断点重跑实验汇报.docx')
