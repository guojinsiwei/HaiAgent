from pathlib import Path
import re

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Cm, Pt, RGBColor


folder = Path('outputs/sage-experiments-zh-20261116')
doc = Document(folder / 'SAGE 实验（中文版）.docx')
out = folder / 'SAGE 实验（三模型修订稿）.docx'
body = doc.element.body
for el in list(body):
    if el.tag != qn('w:sectPr'):
        body.remove(el)
section = doc.sections[0]
section.top_margin, section.bottom_margin = Cm(1.95), Cm(1.95)
section.left_margin, section.right_margin = Cm(2.15), Cm(2.15)
doc.core_properties.title = 'SAGE 实验'
doc.core_properties.subject = '三种基础模型下的主实验与 OSWorld-Verified 消融实验'
normal = doc.styles['Normal']
normal.font.size = Pt(11)
normal.paragraph_format.line_spacing = Pt(16)
normal.paragraph_format.space_after = Pt(5)
sources = {
    '[2]': 'https://arxiv.org/html/2510.02250',
    '[5]': 'https://proceedings.iclr.cc/paper_files/paper/2025/file/36b7acf6f6010652b3f2a433774a66fe-Paper-Conference.pdf',
    '[6]': 'https://proceedings.iclr.cc/paper_files/paper/2025/file/5492ecbce4439401798dcd2c90be94cd-Paper-Conference.pdf',
    '[9]': 'https://arxiv.org/html/2604.21375v1',
    'OSWorld-Verified': 'https://xlang.ai/blog/osworld-verified',
    'VAB-WebArena-Lite': 'https://github.com/THUDM/VisualAgentBench/tree/9055fc299c366ef34700d1710215fb60a0d8c35e/VAB-WebArena-Lite',
    'WebGames': 'https://arxiv.org/abs/2502.18356',
}


def paragraph(text, lead=''):
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = Pt(22)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    if lead:
        p.add_run(lead + '　').bold = True
    for s in re.split(r'(\{[^{}]+\})', text):
        if not s.startswith('{'):
            p.add_run(s)
            continue
        label = s[1:-1]
        link = OxmlElement('w:hyperlink')
        link.set(qn('r:id'), p.part.relate_to(sources[label], RT.HYPERLINK, is_external=True))
        r, t = OxmlElement('w:r'), OxmlElement('w:t')
        t.text = label
        r.append(t)
        link.append(r)
        p._p.append(link)


def caption(text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_after = Pt(4)
    p.add_run(text).bold = True


def note(text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.line_spacing = Pt(13)
    p.add_run(text).font.size = Pt(9)


def make_table(nrows, widths):
    table = doc.add_table(rows=nrows, cols=len(widths))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    for i, width in enumerate(widths):
        table.columns[i].width = Cm(width)
        for cell in table.columns[i].cells:
            cell.width = Cm(width)
    return table


def write_cell(cell, text, bold=False, align_left=False, size=10):
    cell.text = ''
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT if align_left else WD_ALIGN_PARAGRAPH.CENTER
    fmt = p.paragraph_format
    fmt.space_before, fmt.space_after, fmt.line_spacing = Pt(2), Pt(2), Pt(13)
    run = p.add_run(text)
    run.font.size = Pt(size)
    run.bold = bold
    if text == '—':
        run.font.color.rgb = RGBColor.from_string('676767')
    return run


def rule(cell, side, weight, color='303030'):
    pr = cell._tc.get_or_add_tcPr()
    borders = pr.find(qn('w:tcBorders'))
    if borders is None:
        borders = OxmlElement('w:tcBorders')
        pr.append(borders)
    edge = OxmlElement('w:'+side)
    for k, v in {'val':'single','sz':str(weight),'color':color}.items():
        edge.set(qn('w:'+k), v)
    borders.append(edge)


def add_bookmark(run, number):
    start, end = OxmlElement('w:bookmarkStart'), OxmlElement('w:bookmarkEnd')
    start.set(qn('w:name'), 'SageOS'+str(number))
    for el in [start, end]:
        el.set(qn('w:id'), str(number))
    run._r.addprevious(start)
    run._r.addnext(end)


def field_from(run, number):
    fld = OxmlElement('w:fldSimple')
    fld.set(qn('w:instr'), ' REF SageOS'+str(number)+' ')
    run._r.addprevious(fld)
    fld.append(run._r)


doc.add_heading('4　实验', level=1)
paragraph('在相同的交互预算下，让 GUI 智能体利用先前尝试的结果选择下一条路线，能否提高任务成功率？我们在三个基准上比较了 SAGE 与四种基线，并考察方法之间的差距是否随执行模型而改变。随后，我们在 OSWorld-Verified 上分别测量保留任务内经验、利用经验选择路线，以及通过训练改进探索工作流对成功率的影响。')
doc.add_heading('4.1　实验设置', level=2)
paragraph('三个基准对任务完成的要求各有侧重。{OSWorld-Verified} 检查桌面操作后的文件、应用或系统状态。{VAB-WebArena-Lite} 涵盖网站信息检索与业务操作，原生评分器核验最终答案或站点状态。{WebGames} 将浏览器交互组织为独立挑战，智能体须完成指定操作并提交页面显示的成功口令。三项评测均采用截图观察和鼠标、键盘操作，其中 VAB-WebArena-Lite 使用原始截图与坐标动作。单个任务的环境交互上限依次为 50、30 和 15 步。','评测任务')
paragraph('我们分别通过 API 调用 GLM-5.3 Flash、GPT-6.1-Sol 和 Gemini 3.8 Flash 作为执行模型。在每种模型下，五种方法使用相同的测试任务、动作接口和步数预算。OSWorld-Verified 使用与学习集分开的留出集。各方法统一排除缺少 Drive 凭据的桌面任务及缺少官方裁判的 VAB 任务。对于每个基准，我们以预先确定的测试集为分母，报告获得官方满分的任务所占的百分比。','模型与指标')
paragraph('我们选取了两类基线。VLAA-GUI 通过循环检测和完成核验调整执行过程，Agent S3 根据当前轨迹反思下一步操作，两者均采用预先设计的 GUI 工作流 {[9]} {[2]}。另外两种基线自动生成执行策略。AFlow 搜索以代码表示的工作流，ADAS 根据已有设计及其评估结果生成新的智能体程序 {[6]} {[5]}。我们将两者接入相同的 GUI 接口。测试期间，SAGE、AFlow 和 ADAS 均使用冻结的工作流或程序。','基线方法')
doc.add_heading('4.2　主实验结果', level=2)
caption('表 1　三种基础模型下 SAGE 与四种基线的任务成功率（%）')
main = make_table(11, [3.18,2.95,2.4,2.18,1.98,1.95,2.06])
for col, text in ((0,'基准'),(1,'执行模型'),(6,'SAGE')):
    c = main.cell(0,col).merge(main.cell(1,col))
    write_cell(c, text, bold=True, align_left=col<2)
    rule(c,'top',10)
    rule(c,'bottom',5)
for left,right,name in ((2,3,'预先设计的 GUI 工作流'),(4,5,'自动设计方法')):
    c = main.cell(0,left).merge(main.cell(0,right))
    write_cell(c,name,bold=True)
    rule(c,'top',10)
    rule(c,'bottom',3)
for j, name in enumerate(('VLAA-GUI','Agent S3','AFlow','ADAS'),2):
    write_cell(main.cell(1,j),name,bold=True)
    rule(main.cell(1,j),'bottom',5)
models = ['GLM-5.3 Flash','GPT-6.1-Sol','Gemini 3.8 Flash']
for b, bench in enumerate(['OSWorld-Verified','VAB-WebArena-Lite','WebGames']):
    start = 2 + 3*b
    c = main.cell(start,0).merge(main.cell(start+2,0))
    write_cell(c,bench,align_left=True,size=9.5)
    rule(c,'bottom',10 if b==2 else 3)
    for m, model in enumerate(models):
        pos = start+m
        write_cell(main.cell(pos,1),model,align_left=True)
        for j in range(2,7):
            run = write_cell(main.cell(pos,j),'—')
            if b==0 and j==6:
                add_bookmark(run,m+1)
        if m==2:
            for j in range(1,7):
                rule(main.cell(pos,j),'bottom',10 if b==2 else 3)
note('同一行使用相同的执行模型与评测协议。表中横线表示尚待回填的成功率。')
paragraph('以 OSWorld-Verified 为例，使用 GLM-5.3 Flash 时，SAGE 与最强基线〔方法〕的成功率分别为〔　〕% 和〔　〕%。换用 GPT 或 Gemini 后，SAGE 相对各自最强基线的差值分别为〔　〕和〔　〕个百分点。网页任务上的主要差异出现在〔基准、模型〕，SAGE 与〔方法〕相差〔　〕个百分点。在同一模型下，两种方法在另一项网页基准上的差值为〔　〕个百分点。')

heading = doc.add_heading('4.3　OSWorld-Verified 上的消融实验', level=2)
heading.paragraph_format.page_break_before = True
paragraph('主实验给出了完整系统的表现。要解释经验如何影响任务完成，还需要分开考察两个环节。保存一次操作的结果，解决的是界面切换后哪些信息仍然可用。利用这条记录调整探索，则要求智能体判断先前的结论是否仍然适用，以及它为当前路线提供了什么证据。表 2 在相同的桌面测试任务上比较了四种逐步扩展的配置。')
paragraph('基础智能体根据任务指令和屏幕观察生成动作。第二种配置加入任务内记忆，保留操作后的发现、适用条件和对应的交互证据，供本题后续决策查阅。第三种配置沿用同一记忆机制，同时要求智能体依据已有证据选择路线，并对照预期与实际的界面变化决定继续、修正或更换路线。因此，第二行与第三行的差值衡量了经验已经可用时，显式利用经验指导探索所带来的变化。')
paragraph('前三种配置的工作流均由研究者预先设定。完整 SAGE 进一步利用学习阶段的任务轨迹调整重新规划的时机，以及哪些反馈能够传给规划环节。我们将学习结束时的工作流冻结，并与保留记忆和探索机制的初始工作流比较。这样，两组在测试时都能随当前任务的反馈调整路线，差别在于组织这一过程的工作流是否经过自进化。')
caption('表 2　OSWorld-Verified 上各累加配置的任务成功率（%）')
abl = make_table(5,[5.80,3.5,3.4,4.0])
for j, header in enumerate(['配置',*models]):
    c = abl.cell(0,j)
    write_cell(c,header,bold=True,align_left=(j==0))
    rule(c,'top',10)
    rule(c,'bottom',5)
for i,label in enumerate(['基础智能体','＋任务内记忆','＋经验驱动的探索','＋工作流自进化（完整 SAGE）'],1):
    write_cell(abl.cell(i,0),label,bold=i==4,align_left=True)
    for j in range(1,4):
        r = write_cell(abl.cell(i,j),'—')
        if i==4:
            field_from(r,j)
    if i==4:
        for j in range(4):
            rule(abl.cell(i,j),'bottom',10)
note('每行在上一行基础上加入一项机制。最后一行与表 1 中 SAGE 的 OSWorld-Verified 成绩相同。')
paragraph('以〔执行模型〕为例，加入任务内记忆后，成功率由〔　〕% 变为〔　〕%。在同一记忆机制上加入路线探索，成功率为〔　〕%，相对仅提供记忆的配置变化了〔　〕个百分点。进一步用训练所得的工作流替换初始工作流后，三种模型上成功率的变化依次为〔　〕、〔　〕和〔　〕个百分点。')
doc.save(out)
restored = Document(out)
assert [(len(t.rows),len(t.columns)) for t in restored.tables] == [(11,7),(5,4)]
assert len(restored.element.xpath('.//w:bookmarkStart')) == 3
assert len(restored.element.xpath('.//w:fldSimple')) == 3
for model in models:
    assert sum(c.text==model for t in restored.tables for row in t.rows for c in row.cells)==4
print(out.name)
