from pathlib import Path
import re, ast, hashlib, json
from copy import deepcopy
from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

R=Path(__file__).resolve().parent
SRC=Path('C:/Users/54177/Desktop/SAGE中文方法论初稿.docx')
OUT=R/'SAGE中文方法论修订稿.docx'
R.mkdir(exist_ok=True)
before=hashlib.sha256(SRC.read_bytes()).hexdigest()
doc=Document(SRC)
ps=list(doc.paragraphs)
# Reuse the tested OMML builder, without running the old document authoring code.
tree=ast.parse((R.parent/'sage-method/build_method.py').read_text(encoding='utf8'))
defs=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ['mr','expr']]
exec(compile(ast.Module(body=defs,type_ignores=[]),'<existing-omml>','exec'))

def fill(p,text,bold_label=False):
    p.clear()
    for j,part in enumerate(re.split(r'(\$[^$]+\$)',text)):
        if part.startswith('$') and part.endswith('$'):
            m=OxmlElement('m:oMath')
            for node in expr(part[1:-1]):m.append(node)
            p._p.append(m)
        elif part:
            if bold_label and j==0 and '：' in part:
                lead,rest=part.split('：',1);p.add_run(lead+'：').bold=True;p.add_run(rest)
            else:p.add_run(part)
    return p

def replace(i,text):return fill(ps[i],text)
def after(p,text,style=None):
    e=OxmlElement('w:p');p._p.addnext(e)
    n=Paragraph(e,p._parent);n.style=style or 'Normal'
    return fill(n,text)
def delete(p):p._p.getparent().remove(p._p)
def note(p,text):
    runs=p.runs
    if runs:doc.add_comment(runs[0],text=text,author='修订说明',initials='REV')
def equation(i,text):
    p=ps[i];p.clear();m=OxmlElement('m:oMath');mp=OxmlElement('m:oMathPara')
    for n in expr(text):m.append(n)
    mp.append(m);p._p.append(mp)
    p.paragraph_format.keep_with_next=True

replace(0,'SAGE 方法论修订稿')
replace(6,'SAGE 包含两个时间尺度的适应过程：任务内根据交互反馈调整求解路线与经验，训练阶段根据已完成轨迹更新角色工作流。用 $t$ 表示任务内交互步，用 $k$ 索引训练期工作流更新，当前采用的图记为 $G_k$。单个任务绑定固定的图结构，角色按运行状态进入不同分支。底层语言模型参数 $θ$ 在两个过程中均保持固定，更新发生在语义路线、任务内状态及工作流组织层面。')
note(ps[6],'明确区分交互步 t 与训练期工作流更新 k。算法 1 保留条件调度和固定模型参数，不将任务内路线调整写成模型训练。')
replace(8,'视觉—语义转换的目标是把连续界面观测整理成可供规划使用、能够回查来源的任务事实。GUI 截图同时包含控件、文本、布局与外观变化，其中部分变化与当前目标无关，相似外观也可能对应不同的操作结果。SAGE 引入 Converter，将当前截图和已执行交互转换为结构化语义状态，并将无法确认的信息保留为未知项。')
replace(9,'设 $B_t$ 为当前待处理的交互记录，$H_t^{sem}$ 为已有语义记录，转换过程表示为')
equation(10,'z_t=C_θ(g,o_t,B_t,H_t^{sem})=(v_t,Δ_t,Σ_t).')
replace(11,'其中，$C_θ$ 表示固定视觉语言模型在 Converter 专用指令下的调用。输出包含三个相互关联的部分：')
items={
12:'当前界面状态：$v_t$ 记录应用、页面或对话框身份，以及任务相关的可见对象与属性。数值属性保留单位、精度和对象归属；证据不足的身份或效果明确标为未知，避免压缩观测时丢失关键条件。',
13:'证据绑定的交互变化：$Δ_t$ 将已执行操作与真实前后截图关联，分别记录可见变化、相关的未变化属性及尚不能确认的效果。操作意图与观测结果分开保存，并附交互和截图引用。例如，点击保存按钮只说明操作已发出，持久化结果仍需对应证据。',
14:'连续交互片段：$Σ_t$ 按界面与目标对象的连续性组织记录，在页面或对话框发生有意义的切换时划分片段。系统以有界批次处理待转换记录，保留时间顺序和来源，使规划能够查阅紧凑历史，并回溯具体交互。'}
for i,t in items.items():
    fill(ps[i],'• '+t,bold_label=True)
    pf=ps[i].paragraph_format;pf.left_indent=Pt(12);pf.first_line_indent=Pt(-12)
note(ps[12],'保留语义状态三分量，改用粗体引导的紧凑列表。Converter 只整理事实、变化和未知项，其职责边界与原始截图访问方式保持。')
replace(17,'语义路线探索需要判断当前方向为何值得继续，以及什么证据会触发调整。SAGE 以结构化求解路线 $r$ 组织这一过程，将路线内容分为三组：')
fill(ps[18],'• 路线假设与操作机制：说明方案成立的前提，以及达到目标所依赖的操作逻辑。',True)
ps[18].alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
fill(ps[19],'• 目标范围与计划步骤：界定目标对象、作用范围和拟执行的步骤序列。',True)
newroute=after(ps[19],'• 进展信号与调整条件：明确可观察的推进迹象，以及需要补充证据、修订步骤或放弃当前路线的条件。')
fill(newroute,'• 进展信号与调整条件：明确可观察的推进迹象，以及需要补充证据、修订步骤或放弃当前路线的条件。',True)
for p in [ps[18],ps[19],newroute]:
    p.paragraph_format.left_indent=Pt(12);p.paragraph_format.first_line_indent=Pt(-12)
    p.paragraph_format.space_before=Pt(0);p.paragraph_format.space_after=Pt(5)
note(ps[17],'删除未参与后续运算的六字母路线元组，以三组语义字段保留全部内容；路线符号 r 继续用于正文和算法。')
replace(23,'任务内经验保存探索中形成的发现、障碍与条件性操作结论，为后续路线判断提供依据。经验整理被激活时，其状态更新可概括为')
replace(25,'其中，$M_t$ 为当前任务的经验集合，$d_t$ 为基于执行证据形成的解释，$U$ 概括经验整理与更新过程。记录包含适用条件、相关操作、结论及证据引用。规划使用相关经验时，需要判断其在当前应用、页面、对象和状态下是否适用，据此决定采用、复核、调整路线或基于新增证据重试。存在冲突的记录保留争议状态，等待后续观测澄清。经验仅在本任务内部积累；该表达式描述被触发的更新，不要求每次 GUI 动作后都新增经验。')
replace(28,'工作流进化调整各角色何时参与推理，以及信息如何在角色之间传递。不同任务对规划、监测、补证与核验的需求存在差异，SAGE 用可修改的图描述这些协作关系，并通过已完成训练轨迹提出更新：')
replace(32,'训练阶段在预定学习检查点收集已完成且符合学习条件的轨迹。设 $T_k$ 为当前更新使用的训练轨迹，工作流提案器 $Q_θ$ 的候选生成过程记为')
equation(33,'G_k′=Q_θ(G_k,T_k).')
replace(34,'$Q_θ$ 在固定语言模型上分析当前工作流及轨迹中的协作问题，提出对角色配置、连接关系、分支条件或信息传递方式的修改。提案依据关联到实际提供的训练记录。工作流提案器处理训练期的图更新，Planner 处理任务内的求解路线。提案过程允许保留当前版本；未形成运行结构变化的分析结论可供后续提案参考。')
note(ps[32],'将候选生成算子 Pθ 改为 Qθ，与任务内 Planner 区分；其职责、输入和模型参数固定条件保持原意。')
replace(35,'候选首先经过结构与协议检查，包括节点类型、连接引用、分支定义和可达性等约束。系统随后从真实训练轨迹中选取合格片段，构造冻结的交互上下文并核对历史请求前缀。父版本与候选版本从相同的冻结输入运行执行器，进行真实模型调用，在首次产生 GUI 动作请求或合法终态时停止，全程不执行 GUI 动作。')
replace(36,'这项配对局部试运行用于检查候选在真实上下文中的协议符合性与可执行性。通过规定检查的候选可登记为后续任务的试用版本；候选无效、缺少合格片段或检查未通过时，保留当前图及诊断记录。局部检查不提供完整任务成功率的收益结论，更新效果由后续实验衡量。')
note(ps[36],'局部验证保留真实模型调用、同一冻结输入和零 GUI 边界。通过表示候选可以试用，未引入胜率选优或收益已证明的表述。')
replace(37,'训练结束后，系统冻结最终工作流用于测试。测试任务仍可根据界面反馈调整路线并积累本任务经验，图结构不再利用测试轨迹更新。算法 1 汇总两个时间尺度的执行与更新，其中第 6—10 行列出按图触发的操作，具体顺序及是否触发由当前工作流决定。')
for i in [2,9,23,28,32]:ps[i].paragraph_format.keep_with_next=True
for i in [3,10,24,29,33]:ps[i].paragraph_format.keep_with_next=True

# Native, editable algorithm block. Explicit user request authorizes this box.
title=doc.add_paragraph('算法 1  SAGE 任务执行与工作流进化')
title.paragraph_format.first_line_indent=Pt(0);title.paragraph_format.space_before=Pt(10)
title.paragraph_format.keep_with_next=True
for r in title.runs:r.bold=True
algo=[
('输入',0,'训练任务、初始图 $G_0$、固定模型参数 $θ$、既定学习检查点'),
('输出',0,'训练结束后冻结的最终工作流'),
('01',0,'初始化 $k=0$，当前图为 $G_0$，训练轨迹缓存为空'),
('02',0,'按既定题序和学习边界处理训练波次：'),
('03',1,'为本波次任务绑定 $G_k$；各任务初始化观测、路线和任务内经验'),
('04',1,'对每个任务，在任务未结束且资源允许时循环：'),
('05',2,'按 $G_k$ 及运行状态调度可激活节点，并维护其输出'),
('06',2,'Converter 激活时：计算 $z_t=C_θ(g,o_t,B_t,H_t^{sem})$'),
('07',2,'Planner 激活时：结合语义状态、反馈及经验生成或调整路线 $r$'),
('08',2,'Solver 生成可派发动作后：执行 $a_t$，获取 $o_{t+1}$，记录 $e_t$'),
('09',2,'监测激活时形成 $d_t$；经验整理激活时按 $U$ 更新 $M_t$'),
('10',2,'Critic 核验完成证据；证据不足时由图调度补证或恢复分支'),
('11',2,'按实际 GUI 交互推进 $t$，直至完成或受控终止'),
('12',1,'归档已结束任务；仅将符合学习条件的训练轨迹纳入缓存'),
('13',1,'到达学习检查点且本波次收齐时，构造 $T_k$ 并提出候选 $G_k′$'),
('14',1,'候选通过结构与协议检查，且存在合格真实片段时：'),
('15',2,'冻结同一输入并核对历史请求前缀，分别运行父图与候选图'),
('16',2,'真实模型调用；在首个 GUI 动作请求或合法终态处停止，零 GUI'),
('17',1,'通过准入则采用候选为下一波次试用图；否则保留当前图'),
('18',1,'保存提案与检查记录，推进检查点索引 $k$'),
('19',0,'训练结束后冻结最终图；测试沿任务执行循环运行，关闭图更新'),
('20',0,'每个测试任务重新初始化局部经验，保留反馈驱动的路线调整'),
]
table=doc.add_table(rows=1,cols=1)
table.autofit=False
table.columns[0].width=doc.sections[0].page_width-doc.sections[0].left_margin-doc.sections[0].right_margin
pr=table._tbl.tblPr
borders=OxmlElement('w:tblBorders')
for side in ['top','bottom','left','right']:
    e=OxmlElement('w:'+side)
    for key,val in [('val','single'),('sz','4'),('color','777777')]:e.set(qn('w:'+key),val)
    borders.append(e)
pr.append(borders)
cell=table.cell(0,0)
mar=OxmlElement('w:tcMar')
for side in ['top','bottom','left','right']:
    e=OxmlElement('w:'+side);e.set(qn('w:w'),'100');e.set(qn('w:type'),'dxa');mar.append(e)
cell._tc.get_or_add_tcPr().append(mar)
table.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
for j,(num,indent,text) in enumerate(algo):
    p=cell.paragraphs[0] if j==0 else cell.add_paragraph();fill(p,num+'  '+text)
    pf=p.paragraph_format;pf.left_indent=Pt(indent*13);pf.right_indent=Pt(0)
    pf.first_line_indent=Pt(0);pf.space_before=Pt(0);pf.space_after=Pt(2)
    pf.line_spacing=1.08;pf.keep_with_next=j<len(algo)-1
    for r in p.runs:r.font.size=Pt(10.5)

for p in doc.paragraphs:
    p.paragraph_format.widow_control=True
    if p.style.name.startswith('Heading'):p.paragraph_format.keep_with_next=True
for name in ['Title','Heading 1']:
    doc.styles[name].font.color.rgb=RGBColor(0,0,0)
doc.save(OUT)
assert hashlib.sha256(SRC.read_bytes()).hexdigest()==before
text='\n'.join(''.join(t.text or '' for t in p._p.xpath('.//w:t | .//m:t')) for p in list(doc.paragraphs)+list(cell.paragraphs))
assert 'r=(h,m,u' not in text and 'Pθ' not in text
assert '不是' not in text and '而是' not in text
(R/'revised-text.txt').write_text(text,encoding='utf8')
(R/'verification.json').write_text(json.dumps({'source':str(SRC),'source_sha256':before,'output':str(OUT),'source_preserved':True,'sections':4,'algorithm_numbered_lines':20,'omml_objects':len(doc.element.xpath('.//m:oMath')),'comments':len(doc.comments)},ensure_ascii=False,indent=2),encoding='utf8')
print(str(OUT))
