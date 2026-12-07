from pathlib import Path
import re
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Cm, Pt, RGBColor

out = Path('outputs/sage-experiments-zh-20261116/SAGE 实验（中文版）.docx')
out.parent.mkdir(parents=True, exist_ok=True)
doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.left_margin, sec.right_margin = Cm(2.35), Cm(2.35)
sec.top_margin, sec.bottom_margin = Cm(2.0), Cm(2.0)
doc.core_properties.title = 'SAGE 实验'
doc.core_properties.subject = '主实验与 OSWorld-Verified 递进式消融'
for name, east, size in [('Normal','宋体',11),('Heading 1','黑体',19),('Heading 2','黑体',14)]:
    s = doc.styles[name]
    s.font.name = 'Times New Roman'
    s.font.size = Pt(size)
    s.font.bold = name != 'Normal'
    s.font.color.rgb = RGBColor.from_string('171717')
    s.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),east)
    f = s.paragraph_format
    f.space_before = Pt(8 if name == 'Heading 2' else 0)
    f.space_after = Pt(6)
    f.line_spacing = Pt(17.5 if name == 'Normal' else size + 6)
links = {
    'OSWorld-Verified':'https://xlang.ai/blog/osworld-verified',
    'VAB-WebArena-Lite':'https://github.com/THUDM/VisualAgentBench/tree/9055fc299c366ef34700d1710215fb60a0d8c35e/VAB-WebArena-Lite',
    'WebGames':'https://arxiv.org/abs/2502.18356',
    'VLAA-GUI':'https://arxiv.org/abs/2604.21375',
    'Agent S3':'https://openreview.net/forum?id=eve4jBYa8D',
    'ADAS':'https://proceedings.iclr.cc/paper_files/paper/2025/hash/36b7acf6f6010652b3f2a433774a66fe-Abstract-Conference.html',
    'AFlow':'https://proceedings.iclr.cc/paper_files/paper/2025/hash/5492ecbce4439401798dcd2c90be94cd-Abstract-Conference.html'}
def para(content, label=''):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.first_line_indent = Pt(22)
    if label:
        p.add_run(label + '　').bold = True
    for token in re.split(r'(\{[^{}]+\})',content):
        if token.startswith('{'):
            word = token[1:-1]
            hl = OxmlElement('w:hyperlink')
            hl.set(qn('r:id'),p.part.relate_to(links[word],RT.HYPERLINK,is_external=True))
            r = OxmlElement('w:r')
            t = OxmlElement('w:t')
            t.text = word
            r.append(t)
            hl.append(r)
            p._p.append(hl)
        else:
            p.add_run(token)
    return p
def rule(cell, edge, size):
    pr = cell._tc.get_or_add_tcPr()
    borders = pr.find(qn('w:tcBorders'))
    if borders is None:
        borders = OxmlElement('w:tcBorders')
        pr.append(borders)
    e = OxmlElement('w:'+edge)
    for k,v in {'val':'single','sz':str(size),'color':'333333'}.items():
        e.set(qn('w:'+k),v)
    borders.append(e)
def table(title, data, widths):
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_before = Pt(3)
    cap.paragraph_format.space_after = Pt(4)
    cap.paragraph_format.keep_with_next = True
    cap.add_run(title).bold = True
    tab = doc.add_table(rows=len(data), cols=len(widths))
    tab.alignment = WD_TABLE_ALIGNMENT.CENTER
    tab.autofit = False
    for col,w in zip(tab.columns,widths):
        col.width = Cm(w)
    for i,row in enumerate(data):
        for j,value in enumerate(row):
            c = tab.cell(i,j)
            c.width = Cm(widths[j])
            c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = c.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j==0 else WD_ALIGN_PARAGRAPH.CENTER
            pf = p.paragraph_format
            pf.space_before, pf.space_after, pf.line_spacing = Pt(2.5), Pt(2.5), Pt(14.5)
            r = p.add_run(value)
            r.font.size = Pt(10.5)
            r.bold = i==0 or (i==len(data)-1 and j==0)
            if i == 0:
                rule(c,'top',10)
                rule(c,'bottom',4)
            if i == len(data)-1:
                rule(c,'bottom',10)
    tab.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
    return tab
def bookmark(p, name):
    start, end = OxmlElement('w:bookmarkStart'), OxmlElement('w:bookmarkEnd')
    start.set(qn('w:name'), name)
    for el in (start,end):
        el.set(qn('w:id'),'1')
    p.runs[0]._r.addprevious(start)
    p.runs[-1]._r.addnext(end)
def reference(p, name):
    r = p.runs[0]._r
    fld = OxmlElement('w:fldSimple')
    fld.set(qn('w:instr'),' REF '+name+' ')
    r.addprevious(fld)
    fld.append(r)

doc.add_heading('4　实验',1)
para('我们在桌面应用、网站业务流程和浏览器交互挑战中比较了 SAGE 与四种基线的任务成功率，并在 OSWorld-Verified 上逐步加入任务内记忆、语义路线探索和工作流自进化，考察每一步对任务完成的影响。')
doc.add_heading('4.1　实验设置',2)
para('{OSWorld-Verified} 要求智能体操作真实桌面应用，评分器检查文件、应用或系统是否达到指令指定的状态。{VAB-WebArena-Lite} 要求智能体在网站上检索信息或修改记录，由原生评分器核验提交的答案或站点状态。{WebGames} 将浏览器操作设计为独立挑战，例如按顺序操作控件或在标签页间同步信息。智能体完成挑战后须在最终答案中提交页面给出的成功口令。','评测任务')
para('五种方法均使用 GPT-6.1-Sol，通过截图观察界面，使用鼠标和键盘执行操作。VAB-WebArena-Lite 使用原始页面截图和坐标动作。三个基准的单任务交互上限依次为 50、30 和 15 步。同一基准内，各方法使用相同的测试任务与评分规则。OSWorld-Verified 使用与学习集分离的留出集，统一排除缺少 Drive 凭据的任务；VAB-WebArena-Lite 统一排除缺少官方裁判的任务。任务成功率为完整满足评分条件的任务占该基准预定测试范围的百分比，OSWorld-Verified 的部分得分按未完成计。','评测协议'.strip())
para('{VLAA-GUI} 和 {Agent S3} 代表预先设计工作流的 GUI 智能体。前者在执行中检测循环并核验完成状态，后者利用当前轨迹的反思指导后续操作。{AFlow} 和 {ADAS} 代表自动设计方法，分别搜索候选工作流和智能体程序。测试时，自动设计方法执行预先冻结的版本。SAGE 同样冻结训练所得的工作流，保留根据当前任务反馈调整路线的能力。','比较方法')
doc.add_heading('4.2　主实验结果',2)
t = table('表 1　SAGE 与四种基线在三个基准上的任务成功率（%）',
          [['方法','OSWorld-Verified','VAB-WebArena-Lite','WebGames']]+[[method,'待填','待填','待填'] for method in ('VLAA-GUI','Agent S3','AFlow','ADAS','SAGE')], [3.65,4.05,4.65,3.95])
bookmark(t.cell(5,1).paragraphs[0],'SAGE_OS_rate')
para('在 OSWorld-Verified、VAB-WebArena-Lite 和 WebGames 上，SAGE 与各自最强基线的成功率差分别为［±x.x］、［±x.x］和［±x.x］个百分点（表 1）。其中，SAGE 与最强基线差距最大的是［基准］，两者的成功率分别为［x.x］% 和［x.x］%。')

doc.add_page_break()
doc.add_heading('4.3　OSWorld-Verified 上的消融实验',2)
para('在桌面任务中，智能体既要记住前面操作改变了什么，也要判断这些变化是否支持当前路线。即便已经发现关键线索，工作流仍可能过早结束任务。为区分这三个决策环节，我们在相同的留出任务上比较了表 2 的四种配置。各配置共享基础模型、截图与动作接口、交互步数上限和官方评分器。')
para('基础智能体根据任务指令和界面观察生成下一步动作。加入任务内记忆后，智能体将已执行的操作、观察到的结果及其适用条件记录下来，供同一任务的后续步骤查阅。以电子表格排序为例，记住“金额列已经升序”和“客户与金额的对应关系仍待核验”，可以在切换视图后保留两项要求各自的进展。每个新任务都从空的任务内记忆开始。','基础智能体与任务内记忆')
para('第三种配置在记忆之上加入路线探索。智能体为当前路线指定成立前提和可观察的进展信号，根据动作前后的界面变化决定继续执行、补充观察或更换路线。在排序任务中，如果金额已经升序，却发现同一客户对应的金额发生变化，智能体便有依据重新检查排序范围。此时需要修改所选数据范围，重复点击排序按钮无法修复已经错位的记录。该配置在所有任务中使用同一初始工作流。','加入路线探索')
para('完整 SAGE 在学习阶段利用已完成的任务轨迹调整角色之间传递的信息，以及规划、监测和完成核验的触发条件。例如，一条轨迹可能揭示，监测环节已经发现记录错位，完成核验时却没有收到这条观察。这样的轨迹为修改信息传递路径提供了依据。训练结束后冻结工作流，再用于留出任务。第三种配置与完整 SAGE 的比较因此衡量了经过训练的工作流相对初始工作流的变化。','加入工作流自进化')
t = table('表 2　OSWorld-Verified 上各累加配置的任务成功率（%）',
          [['配置','任务内记忆','路线探索','工作流自进化','成功率（%）'],
           ['基础智能体','关','关','关','待填'],['加入任务内记忆','开','关','关','待填'],
           ['进一步加入探索','开','开','关','待填'],['完整 SAGE','开','开','开','待填']], [4.4,2.9,2.5,3.4,3.1])
reference(t.cell(4,4).paragraphs[0],'SAGE_OS_rate')
para('加入任务内记忆后，成功率相对基础智能体变化了［±x.x］个百分点。在保留记忆的条件下，启用路线探索使成功率进一步变化了［±x.x］个百分点。将初始工作流替换为训练后冻结的工作流，两者相差［±x.x］个百分点。三项差值均以后一个配置的成功率减去前一个配置的成功率计算。')
doc.save(out)
check = Document(out)
assert [(len(t.rows), len(t.columns)) for t in check.tables] == [(6,4),(5,5)]
assert len(check.element.xpath('.//w:fldSimple')) == 1
print(out)
