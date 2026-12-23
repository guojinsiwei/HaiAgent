from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.oxml import OxmlElement as OX
from docx.oxml.ns import qn
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
from pathlib import Path
import json,csv
BASE=Path(__file__).parent
ROOT=BASE.parents[2]
DATA=ROOT/'experiment_records'/'motivation-classics-20261220'
def read(p):return json.loads(p.read_bytes())
f=read(ROOT/'experiment_records/ead-five25-sol-20261220/semantics/paired25'/'fork_summary.json')['results']
z=read(DATA/'twins01'/'matched.json')
main=z['0']['none+example+verified+bank']
late=z['1']['none+example+verified+bank']
rep=read(BASE/'replication.json')
assert main['blocks']==late['blocks']==65 and len(main['units'])==9
assert all(rep[k]['used_blocks']==65 for k in ('early','reveal'))
assert rep['early']['means']['bank']['current']==0.402778 and rep['reveal']['means']['bank']['current']==0.986111
assert late['av']['bank']['other_viable']==1
assert main['contrasts']['bank-none']['other_viable']['ci']==[-0.55556,-0.13889]
assert f['1']['cmd_diff']['ead_vs_fixed']['n']==28 and f['6']['dir_diff']['ead_vs_fixed']['n']==25
doc=Document()
sec=doc.sections[0]
sec.page_width=Inches(8.5);sec.page_height=Inches(11)
sec.left_margin=sec.right_margin=sec.top_margin=sec.bottom_margin=Inches(1)
sec.footer_distance=Inches(.48)
doc.core_properties.title='长程终端任务中的语义探索与搜索空间调节'
doc.core_properties.author='李泽昊'
doc.core_properties.subject='从高熵探索与经验引导的局限到上下文感知的语义探索'
def el(tag,**kw):
    v=OX('w:'+tag)
    for k,a in kw.items():v.set(qn('w:'+k),str(a))
    return v
def font(x,cn,sz,bold=False):
    x.font.name='Times New Roman';x.font.size=Pt(sz);x.font.bold=bold
    x.font.color.rgb=RGBColor(0,0,0)
    props=x.element.get_or_add_rPr() if hasattr(x,'element') else x._element.get_or_add_rPr()
    fonts=props.rFonts
    for k in list(fonts.attrib):
        if 'theme' in k.lower():del fonts.attrib[k]
    for att in ('ascii','hAnsi','cs','eastAsia'):fonts.set(qn('w:'+att),cn if att=='eastAsia'else 'Times New Roman')
    props.append(el('lang',val='en-US',eastAsia='zh-CN'))
def style(name,cn,sz,leading,before,after,bold=False):
    st=doc.styles[name] if name in doc.styles else doc.styles.add_style(name,WD_STYLE_TYPE.PARAGRAPH)
    if name not in ['Normal','Heading 1','Title']:st.base_style=doc.styles['Normal']
    font(st,cn,sz,bold)
    p=st.paragraph_format
    p.space_before=Pt(before);p.space_after=Pt(after);p.line_spacing=Pt(leading)
    p.widow_control=True;p.keep_with_next=name in ['Title','Heading 1','CaptionLabel']
    for q in st.element.xpath('./w:pPr/w:pBdr|./w:rPr/w:spacing|./w:rPr/w:kern'):q.getparent().remove(q)
    pp=st.element.get_or_add_pPr()
    pp.append(el('snapToGrid',val=0));pp.append(el('autoSpaceDE',val=0));pp.append(el('autoSpaceDN',val=0))
    return st
style('Normal','宋体',12,18,0,6)
style('Title','黑体',18,25,0,10,True)
style('Heading 1','黑体',14,21,8,5,True)
style('CaptionLabel','黑体',10.5,15,2,4,False)
style('TableText','宋体',11,15,0,0)
style('SourceNote','宋体',10,14,4,6)
style('Footer','宋体',10,14,0,0)
for grid in sec._sectPr.xpath('./w:docGrid'):sec._sectPr.remove(grid)
def p(txt,st='Normal',center=False,before=0):
    a=doc.add_paragraph(style=st)
    a.alignment=Align.CENTER if center else (Align.JUSTIFY if st=='Normal'else Align.LEFT)
    if before:a.paragraph_format.space_before=Pt(before)
    for i,part in enumerate(txt.split('**')):
        if not part:continue
        r=a.add_run(part)
        if i%2:font(r,'黑体',12,True)
    return a
def head(txt):return p(txt,'Heading 1')
def tab(widths,rows,nleft):
    t=doc.add_table(rows=0,cols=len(widths))
    t.autofit=False;t.alignment=WD_TABLE_ALIGNMENT.CENTER
    pr=t._tbl.tblPr
    border=el('tblBorders')
    for edge in ['top','bottom','insideH','left','right','insideV']:
        edgekind='single' if edge in ['top','bottom','insideH'] else 'nil'
        border.append(el(edge,val=edgekind,sz=7 if edge!='insideH'else 4,color='8C8C8C' if edge!='insideH' else 'D9D9D9'))
    pr.append(border)
    padding=el('tblCellMar')
    for edge in ('top','bottom','left','right'):padding.append(el(edge,w=66 if edge in ('top','bottom') else 96,type='dxa'))
    pr.append(padding)
    for col,w in zip(t.columns,widths):col.width=Pt(w)
    for i,row in enumerate(rows):
        tr=t.add_row();rp=tr._tr.get_or_add_trPr();rp.append(el('cantSplit'))
        if i==0:rp.append(el('tblHeader'))
        for j,(cell,txt) in enumerate(zip(tr.cells,row)):
            cell.width=Pt(widths[j]);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            a=cell.paragraphs[0];a.style='TableText'
            a.alignment=Align.LEFT if j<nleft else Align.RIGHT
            a.paragraph_format.keep_with_next=(i==0)
            r=a.add_run(txt)
            if i==0:
                font(r,'黑体',10.5,True)
                cell._tc.get_or_add_tcPr().append(el('shd',fill='F0F1F2',val='clear'))
    return t
def pct(x):return f'{x:.1%}'
def signed(x):return f'{100*x:+.1f}'.replace('-','−') if abs(x)>1e-9 else '0.0'
ft=sec.footer.paragraphs[0];ft.style='Footer';ft.alignment=Align.CENTER
ft._p.append(el('fldSimple',instr=' PAGE '))
p('长程终端任务中的语义探索与搜索空间调节','Title',True)
p('在长程命令行任务中，智能体既要寻找新的解题路线，也要决定何时放弃旧路线。我们把当前仍在考虑的解释或解法称为**语义搜索空间**，通过两组对照考察高熵探索能否拓宽这一空间，以及历史经验何时会使它过早收缩。')
head('一、提高采样温度，能让智能体调查更多不同的问题吗？')
p('在 SWE-Verified 的 pylint-4970 任务中，高温采样给出了四条不同的 grep 命令。有的同时搜索源码和文档，有的只搜索指定目录的 Python 文件。四条命令都在找触发重复代码告警的最小行数阈值，却没有一条检查将阈值设为零后是否还会告警。')
p('**实验设计**　从 30 道 SWE-Verified 任务中提取开局和完成前五轮交互后的状态。我们在 mini-SWE-agent 中用前期高温、随后退火的 EAD 策略研究高熵探索，以固定温度 0.3 为对照。EAD 在两个采样点的温度分别为 1.2 和 0.82。给定完全相同的交互历史，每种策略各生成四条候选命令，不执行命令。')
p('隐藏方法名后，我们用模型辅助标注每条命令想回答的问题。复合命令取首个实质调查目的。每题内将合格命令两两配对，分别计算文本不同的比例，以及两条命令指向不同明确问题的比例，最后按题等权平均。')
p('表 1　同一交互状态下两条候选命令的差异率','CaptionLabel')
rr=[['采样位置','比较内容','固定温度','EAD','差值（百分点）','95% 区间']]
for stage,where in [('1','开局（28 题）'),('6','第六步（25 题）')]:
    for k,title in [('cmd_diff','命令文本'),('dir_diff','调查方向')]:
        a=f[stage][k];b=a['ead_vs_fixed']
        rr.append([where,title,pct(a['means']['fixed']),pct(a['means']['ead']),signed(b['mean']),f"[{signed(b['lo'])}, {signed(b['hi'])}]"])
tab([94,70,66,54,90,94],rr,2)
p('注　原实验另含两组规划干预。表中仅比较未加干预的两组，沿用四组均完成四次采样且各有至少两条合格命令的题。差值在舍入前计算，95% 区间按题配对重采样 10,000 次。','SourceNote')
p('**结果与分析**　开局时，EAD 的命令差异率比固定温度高 9.5 个百分点，但 28 题中仅 2 题的调查方向更丰富。第六步，EAD 有 92.0% 的命令对写法不同，只有 29.3% 指向不同问题，后者与固定温度组的 30.7% 接近。')
p('高温采样可以增加表达变化，却不能保证探索范围随之扩大。决定下一条命令时，智能体还需要判断它能否帮助区分当前仍有可能的解释。')
p('实验设置　两组动机实验均通过 RelayCore 调用 DeepSeek。实验一及实验二复测的请求与返回模型均为 deepseek-v4.1-flash-1214，实验二首测为 deepseek-v4.1-flash。服务端未另披露快照和指纹。','SourceNote')
head('二、相似的成功经验，会让智能体过早排除有效路线吗？').paragraph_format.page_break_before=True
p('**实验设计**　我们从 SWE-Verified 中选出 18 道已有补丁通过官方测试的题，按症状相似、修复方向不同组成 9 对。为每对题编写共同症状和四条候选路线，其中两条分别来自两道题的有效补丁。两题轮流充当历史案例和当前任务，选项顺序轮换四次。')
p('在温度 0.3 下，模型根据共同症状保留一至四条路线并排序。我们改变模型看到的历史信息，包括无经验、结果未知的旧案例、已知成功的同一案例，以及按 ReasoningBank 模板从该案例成功轨迹中提炼的经验。随后补充当前题的详细描述，允许重新选择。')
p('表 2　只看到共同症状时，模型保留了哪些调查路线','CaptionLabel')
rr=[['提供的信息','平均保留数','两条均保留','保留本题路线','首选旧题路线']]
for a,desc in [('none','无经验'),('example','旧案例，结果未知'),('verified','旧案例，已通过'),('bank','提炼的成功经验')]:
    g=main['av'][a]
    rr.append([desc,format(g['width'],'.2f')+' 条',pct(g['both']),pct(g['other_viable']),pct(g['prior_first'])])
tab([121,76,83,94,94],rr,1)
p('注　四组共 72 个轮换条件，65 个有完整配对。每个方向先对轮换取均值，再依次对两个方向和 9 对故障等权平均。“两条”指旧题和本题各自通过官方测试的路线。','SourceNote')
p('**结果与分析**　与无经验组相比，提炼经验组平均少保留 1.02 条路线。本题有效路线的保留率从 89.8% 降至 54.6%，下降 35.2 个百分点。补充题面后，该组的保留率恢复到 100%，首选本题路线的比例达到 97.2%。',before=3)
p('例如，xarray-3095 和 xarray-7393 都出现索引坐标类型变化。看到前者的经验后，模型四次都只保留“复制索引时如何保留类型”。读到后者的题面后，四次都将“从多级索引提取值时如何转换类型”调至首位。')
p('在同一批故障对上复测，本题路线的早期保留率仍从 94.0% 降至 40.3%，补充题面后回升至 98.6%。这说明在症状相似、原因不同的情形下，过早采用旧解法会暂时排除可行路线。')
head('三、由搜索空间的扩展与收缩引出上下文感知的语义探索')
p('**贡献一**揭示了两种探索偏差。扩展搜索时，命令变了，调查的问题可能没变。收缩搜索时，旧经验可能让智能体过早放弃可行路线。智能体该如何依据当前上下文，决定何时开辟新方向、何时集中验证已有假设？')
p('**贡献二**据此提出上下文感知的语义探索框架 Delta。系统从终端交互中提取任务目标、已执行操作、环境变化与待验证假设，形成多智能体共享的结构化上下文。规划时区分候选路线要回答的问题，执行时检查旧经验的适用条件，再依据检查结果决定继续深入、换路或恢复此前搁置的方向。')
doc.save(BASE.parent/'长程终端任务中的语义探索与搜索空间调节.docx')
