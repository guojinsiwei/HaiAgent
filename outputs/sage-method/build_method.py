from pathlib import Path
import re
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ROOT = Path(__file__).resolve().parent
doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.5), Inches(11)
sec.top_margin = sec.bottom_margin = Inches(.8)
sec.left_margin = sec.right_margin = Inches(.85)
normal = doc.styles['Normal']
normal.font.name = 'Times New Roman'
normal.font.size = Pt(11)
normal.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), '宋体')
normal.paragraph_format.line_spacing = 1.25
normal.paragraph_format.space_after = Pt(6)
normal.paragraph_format.first_line_indent = Pt(22)
for name, size in [('Title', 18), ('Heading 1', 13)]:
    st = doc.styles[name]
    st.font.name = 'Times New Roman'
    st.font.size = Pt(size)
    st.font.color.rgb = RGBColor(0, 0, 0)
    st.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), '黑体')
    st.paragraph_format.first_line_indent = Pt(0)
    st.paragraph_format.space_before = Pt(12)
    st.paragraph_format.space_after = Pt(8)

def mr(text):
    r = OxmlElement('m:r')
    t = OxmlElement('m:t')
    t.text = text
    r.append(t)
    return r

def expr(text):
    result = []
    for token in re.findall(r'[A-Za-zΔΣΓπθ]+(?:_[A-Za-z0-9θ]+|_\{[^}]+\})?(?:\^\{[^}]+\})?|.', text):
        m = re.fullmatch(r'([^_^]+)(?:_\{([^}]+)\}|_([A-Za-z0-9θ]+))?(?:\^\{([^}]+)\})?', token)
        if m and (m[2] or m[3] or m[4]):
            base, sub, sup = m[1], m[2] or m[3], m[4]
            tag = 'm:sSubSup' if sub and sup else ('m:sSub' if sub else 'm:sSup')
            node = OxmlElement(tag)
            e = OxmlElement('m:e'); e.append(mr(base)); node.append(e)
            if sub:
                s = OxmlElement('m:sub'); s.append(mr(sub)); node.append(s)
            if sup:
                s = OxmlElement('m:sup'); s.append(mr(sup)); node.append(s)
            result.append(node)
        else:
            result.append(mr(token))
    return result

def equation(text):
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = Pt(0)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(8)
    mp = OxmlElement('m:oMathPara')
    math = OxmlElement('m:oMath')
    for x in expr(text): math.append(x)
    mp.append(math); p._p.append(mp)

def paragraph(text):
    p = doc.add_paragraph()
    symbols = {'oₜ₊₁':'o_{t+1}', 'Hₜˢᵉᵐ':'H_t^{sem}', 'oₜ':'o_t', 'aₜ':'a_t', 'Gₖ':'G_k', 'Bₜ':'B_t', 'Cθ':'C_θ', 'vₜ':'v_t', 'Δₜ':'Δ_t', 'Σₜ':'Σ_t', 'Mₜ':'M_t', 'dₜ':'d_t', 'Vₖ':'V_k', 'Eₖ':'E_k', 'Γₖ':'Γ_k', 'Tₖ':'T_k', 'Pθ':'P_θ'}
    for part in re.split('('+'|'.join(map(re.escape, symbols))+')', text):
        if part in symbols:
            m = OxmlElement('m:oMath')
            for node in expr(symbols[part]): m.append(node)
            p._p.append(m)
        elif part: p.add_run(part)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

title = doc.add_paragraph('SAGE 中文方法论初稿', 'Title')
title.alignment = WD_ALIGN_PARAGRAPH.CENTER

content = [
('h','3.1 问题定义与框架总览'),
('p','给定自然语言任务目标 g，GUI 智能体通过观察界面并执行鼠标、键盘等操作完成任务。在交互时刻 t，智能体接收截图 oₜ，生成动作 aₜ，并在动作执行后获得新的观测 oₜ₊₁。我们将一次已执行交互表示为'),
('e','e_t=(o_t,a_t,o_{t+1}),'),
('p','其中，动作记录描述实际执行的操作，前后截图提供操作效果的视觉证据。由于单张截图只能反映当前可见界面，智能体需要结合历史交互理解状态变化，并对尚未观察到的结果保留不确定性。'),
('p','SAGE 将这一过程组织为语义转换、路线规划、执行监测与动作生成之间的协作。视觉—语义转换角色从截图及已执行交互中提取结构化事实；规划角色据此形成求解路线；执行角色将路线落实为具体 GUI 动作；监测角色利用新的观测评估执行效果，并为路线调整提供反馈。工作流还包含完成核验、补充证据和恢复等分支，用于处理证据不足、协议异常及完成声明。'),
('p','这些角色及其调用关系由工作流图 Gₖ 管理，其中 k 表示工作流版本。单个任务执行期间，图结构保持固定，角色根据当前状态进入不同分支，求解路线与任务内经验随交互持续更新。训练阶段利用已完成轨迹生成新的工作流版本，并在后续任务中采用。整个过程中，底层语言模型参数保持固定，方法的适应发生在语义路线、任务内状态及角色工作流层面。'),
('h','3.2 任务导向的视觉—语义转换'),
('p','GUI 截图同时包含控件、文本、布局与外观变化，而任务规划需要理解这些视觉信息对应的对象、状态及操作关系。直接处理连续截图时，相似的界面外观可能对应不同的操作结果，局部视觉变化也可能与任务目标无关。为形成便于后续推理的观测表示，SAGE 引入视觉—语义转换角色 Converter，将当前截图和已执行交互整理为具有明确证据来源的语义描述。'),
('p','设 Bₜ 为当前待处理的交互记录，Hₜˢᵉᵐ 为已有语义记录，转换过程表示为'),
('e','z_t=C_θ(g,o_t,B_t,H_t^{sem}),  z_t=(v_t,Δ_t,Σ_t),'),
('p','其中，Cθ 由固定视觉语言模型在专用角色指令下实现。vₜ 描述当前界面，Δₜ 描述已执行操作对应的视觉变化，Σₜ 则对连续交互进行片段化整理。'),
('p','当前界面描述 vₜ 包括应用及页面或对话框身份、任务相关的可见对象与属性，以及尚未确认的信息。对于数值属性，转换过程同时保留可见单位、精度和对象归属，避免在语义压缩中丢失影响操作含义的信息。当截图不足以确认对象身份或操作效果时，相应内容被记录为未知项。'),
('p','交互变化描述 Δₜ 将每次操作与其真实前后截图绑定，分别记录可见变化、相关的未变化属性和无法从当前界面确认的效果。操作意图与观测结果分别保留。例如，点击保存按钮能够证明保存操作已被发出，文件是否持久化仍需相应的可见证据。每条变化记录均引用原始交互和截图标识，以便后续角色回查。'),
('p','片段表示 Σₜ 按照界面与目标对象的连续性组织交互，在页面、对话框等发生有意义的切换时划分片段。系统通过有界批次处理待转换记录，并保留其时间顺序与来源。这种组织方式为规划提供紧凑的历史视图，同时保留访问具体交互证据的能力。'),
('p','Converter 的职责限于整理视觉事实、变化和未知项。任务是否取得进展、失败原因以及下一条路线由后续角色结合任务目标判断。原始截图仍可供执行与核验角色使用，使结构化语义描述与直接视觉观察共同支持决策。'),
('h','3.3 反馈驱动的语义路线探索'),
('p','在语义表示基础上，SAGE 以求解路线组织探索。每条路线描述一种具有明确前提和预期结果的操作方案：'),
('e','r=(h,m,u,π,p,b),'),
('p','其中，h 为路线假设，m 为操作机制，u 为目标对象或作用范围，π 为计划步骤，p 为可观察的进展信号，b 为需要放弃或重新考虑该路线的条件。'),
('p','Planner 结合原始任务、当前语义描述、已有路线及相关交互反馈生成和评估候选路线。当某个未知条件影响路线选择时，规划可以包含用于确认该条件的 GUI 检查。候选之间的差异体现在求解前提、操作机制或目标范围上，使探索能够覆盖具有不同依据的求解方向。Solver 根据当前路线与界面观测生成具体动作，动作执行后的结果继续进入观测和反馈过程。'),
('p','Monitor 对照当前路线的进展信号分析前后截图，将执行情况描述为取得进展、停滞、不确定或退步，并提供对应的交互证据。Planner 在此基础上重新评估路线，决定继续执行、修订步骤、补充观测或切换方向。路线反馈还需要与原始任务要求关联，避免将局部操作的完成误认为整体目标的实现。'),
('p','这一过程区分局部执行问题、尚未完成的目标与路线前提失效。例如，输入未进入预期控件可能需要恢复焦点；某项修改尚未提交，意味着相关目标仍待完成；只有当观测证据反驳了路线依赖的前提时，才将其判断为路线假设失效。对持续停滞或已被反驳的路线，规划需要给出诊断依据，并重新评估替代方案。切换路线时，已经完成且仍然有效的子目标继续保留。'),
('p','任务内经验用于保存上述过程中形成的发现、障碍和条件性操作结论。其更新可概括为'),
('e','M_{t+1}=U(M_t,e_t,d_t),'),
('p','其中，Mₜ 为当前任务的经验集合，dₜ 为基于执行证据形成的解释。经验记录包含适用条件、相关操作、结论及证据引用。规划使用召回经验时，需要判断其在当前应用、页面、对象和状态下是否适用，并明确选择采用、复核、调整路线或基于新增证据重试。存在冲突的经验保留争议状态，等待后续观测澄清。当前配置的经验在任务内部积累，不通过跨任务任务经验库传递。'),
('p','工作流同时提供基于证据的完成核验。进入核验分支后，Critic 将原始任务要求与当前截图及已执行交互进行比较。对于缺少支持的条件，核验过程提出具体 GUI 检查，由执行角色获取新的观测，再判断目标对象、请求效果及必要的作用范围或持久化要求是否得到支持。智能体内部的完成判断与基准官方评分分别处理。'),
('h','3.4 轨迹驱动的角色工作流进化'),
('p','不同任务对规划、监测、补证与核验的需求存在差异。SAGE 使用可修改的工作流图描述这些推理过程，并利用训练轨迹调整其组织方式：'),
('e','G_k=(V_k,E_k,Γ_k).'),
('p','其中，Vₖ 为节点集合，包含 Converter、Planner、Monitor、Solver、Critic 等推理角色，以及证据检索、恢复、动作派发和终止处理等执行操作；Eₖ 描述节点之间的控制连接；Γₖ 描述分支与激活条件。角色通过执行器维护的状态、路线及证据记录交换信息。'),
('p','工作流根据运行状态选择后续节点。例如，当前证据不足时可以进入补证分支，执行异常可以触发恢复，完成声明可以进入核验流程。图中的有界循环允许系统在必要时重复相关推理步骤。每个任务绑定一个确定的工作流版本，以保持该任务内部的执行规则一致。'),
('p','训练阶段按预定检查点收集已完成任务的轨迹。设 Tₖ 为当前更新所使用的训练轨迹，候选生成过程记为'),
('e',"G_k′=P_θ(G_k,T_k),"),
('p','其中，Pθ 使用固定语言模型分析当前工作流及轨迹中的协作问题，提出对角色配置、连接关系、分支条件或信息传递方式的修改。提案依据需要关联到实际展示的训练记录。学习过程也允许保留当前版本；没有形成运行结构变化的分析结论可作为后续提案的参考。'),
('p','候选首先经过结构与协议检查，包括节点类型、连接引用、分支定义和可达性等约束。随后，系统从真实训练轨迹中构造冻结的交互上下文，在核对历史请求前缀后，分别使用父版本和候选版本运行执行器。两个版本从相同的冻结起始上下文出发，进行真实模型调用，并在首次产生 GUI 动作请求时停止，不向环境执行该动作。'),
('p','上述局部试运行用于检查候选在实际上下文中的协议符合性与可执行性。通过规定检查的候选可登记为后续任务试用版本；检查失败时保留原版本及相应诊断记录。该过程不以局部试运行代替完整任务收益评估，工作流更新对任务成功率的影响由后续实验衡量。'),
('p','训练结束后，系统冻结最终工作流用于测试。测试任务仍根据界面反馈调整路线并积累本任务经验，工作流结构不再利用测试轨迹更新。由此，SAGE 将任务内的反馈驱动探索与训练阶段的工作流进化连接起来，在固定基础模型的条件下调整求解过程及其推理组织方式。'),
]
for kind, text in content:
    if kind == 'h': doc.add_paragraph(text, 'Heading 1')
    elif kind == 'e': equation(text)
    else: paragraph(text)
footer = sec.footer.paragraphs[0]
footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
field = OxmlElement('w:fldSimple'); field.set(qn('w:instr'), 'PAGE'); footer._p.append(field)
dest = ROOT / 'SAGE中文方法论初稿.docx'
for root in (doc.element, doc.styles.element):
    for border in root.xpath('//w:pBdr'):
        border.getparent().remove(border)
doc.save(dest)
print(dest)
print('paragraphs', len(doc.paragraphs), 'equations', len(doc.element.xpath('//m:oMath')))
