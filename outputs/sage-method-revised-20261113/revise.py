from pathlib import Path
from copy import deepcopy
import re, json, hashlib
from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ROOT=Path(__file__).resolve().parent
SOURCE=Path('C:/Users/54177/Desktop/SAGE中文方法论初稿.docx')
OUT=ROOT/'SAGE中文方法论修订稿.docx'
doc=Document(SOURCE)
source_hash=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
original=list(doc.paragraphs)

def mr(text):
    r=OxmlElement('m:r');t=OxmlElement('m:t');t.text=text;r.append(t);return r

def expr(text):
    out=[]
    for token in re.findall(r'[A-Za-zΔΣΓπθ]+(?:_[A-Za-z0-9θ]+|_\{[^}]+\})?(?:\^\{[^}]+\})?|.',text):
        m=re.fullmatch(r'([^_^]+)(?:_\{([^}]+)\}|_([A-Za-z0-9θ]+))?(?:\^\{([^}]+)\})?',token)
        if m and (m[2] or m[3] or m[4]):
            base,sub,sup=m[1],m[2] or m[3],m[4]
            node=OxmlElement('m:sSubSup' if sub and sup else ('m:sSub' if sub else 'm:sSup'))
            e=OxmlElement('m:e');e.append(mr(base));node.append(e)
            for tag,val in [('m:sub',sub),('m:sup',sup)]:
                if val:
                    el=OxmlElement(tag);el.append(mr(val));node.append(el)
            out.append(node)
        else: out.append(mr(token))
    return out

def clear(p):
    for c in list(p._p):
        if c.tag!=qn('w:pPr'):p._p.remove(c)

def write(p,text):
    clear(p)
    for part in re.split(r'(\$[^$]+\$|\*\*[^*]+\*\*)',text):
        if part.startswith('$') and part.endswith('$'):
            m=OxmlElement('m:oMath')
            for node in expr(part[1:-1]):m.append(node)
            p._p.append(m)
        elif part:
            bold=part.startswith('**') and part.endswith('**')
            r=p.add_run(part[2:-2] if bold else part);r.bold=bold
    p.paragraph_format.widow_control=True
    if '**' in text:
        p.paragraph_format.first_line_indent=Pt(0)
        p.paragraph_format.keep_together=True

def equation(p,text):
    clear(p);p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.first_line_indent=Pt(0)
    p.paragraph_format.keep_with_next=True
    mp=OxmlElement('m:oMathPara');m=OxmlElement('m:oMath')
    for n in expr(text):m.append(n)
    mp.append(m);p._p.append(mp)

updates={
0:'SAGE 方法论',
2:'给定自然语言任务目标 $g$，GUI 智能体通过观察界面并执行鼠标、键盘等操作完成任务。在交互时刻 $t$，智能体接收截图 $o_t$，生成动作 $a_t$，并在执行后获得新的观测 $o_{t+1}$。一次已执行交互记为',
4:'其中，动作记录描述实际执行的操作，前后截图提供操作效果的视觉证据。单张截图仅反映当前可见界面，智能体需要结合历史交互理解状态变化，并对尚未观察到的结果保留不确定性。',
5:'SAGE 通过语义转换、路线规划、动作生成与执行监测的协作组织任务求解。Converter 从截图及已执行交互中整理任务相关事实；Planner 据此形成求解路线；Solver 将路线落实为 GUI 动作；Monitor 利用新的观测判断进展并反馈给规划过程。Critic 及补证、恢复分支负责核对完成条件，处理证据不足和执行异常。',
6:'这些角色及其调用关系由工作流图 $G_k$ 管理，其中 $k$ 表示工作流版本。单个任务内，图结构保持固定，角色依据当前状态进入不同分支，求解路线和任务内经验随交互更新。训练阶段利用已完成任务的轨迹提出候选工作流，经检查后决定是否在后续任务中采用。由此，任务内的路线调整与任务间的工作流更新分别承担即时反馈适应和推理流程改进；底层模型参数 $θ$ 始终固定。',
8:'任务规划需要知道当前具备哪些条件、操作改变了什么，以及哪些结果仍未确认。GUI 截图包含控件、文本、布局和外观变化，这些信息需要结合任务目标才能形成对求解有用的状态描述。SAGE 引入视觉—语义转换角色 Converter，将当前视觉观测与已执行交互整理为可回查的结构化事实，为后续探索提供依据。',
9:'设 $B_t$ 为当前待转换的交互记录，$H_t^{sem}$ 为已有语义记录。Converter 的输入输出关系表示为',
11:'其中，$C_θ$ 由固定视觉语言模型在专用角色指令下实现。输出 $z_t$ 包含当前界面描述 $v_t$、交互变化 $Δ_t$ 和连续交互片段 $Σ_t$，分别回答“当前可见什么”“操作后发生了什么”和“这些变化如何连续发生”。',
12:'**当前界面状态。**$v_t$ 记录应用、页面或对话框身份，任务相关的可见对象与属性，以及尚未确认的信息。数值属性保留可见单位、精度和对象归属，防止语义整理丢失影响操作含义的细节。无法从截图确认的内容标记为未知，历史语义记录不替代当前界面证据。',
13:'**证据绑定的交互变化。**$Δ_t$ 将已执行操作与真实前后截图绑定，记录可见变化、相关的未变化属性及无法确认的效果。操作意图和观测结果分别保留：例如，保存按钮的点击记录表明该点击已执行，文件是否持久化仍需相应证据。变化记录引用原始交互与截图标识，供后续角色回查。',
14:'**连续交互片段。**$Σ_t$ 按界面与目标对象的连续性组织交互，在页面、对话框等发生有意义的切换时划分片段。系统以有界批次处理待转换记录，保留时间顺序和证据来源，使规划能够查看紧凑的历史描述，并在需要时定位具体交互。',
15:'Converter 负责整理视觉事实、变化与未知项；进展判断、原因分析和路线选择由后续角色完成。原始截图同时保留给动作生成与核验角色，支持控件定位和视觉检查。',
17:'SAGE 将探索组织为可依据反馈修订的求解路线。路线说明方案成立的前提、采用的操作方式和预期结果，使智能体能够判断当前方向是否仍有依据。每条路线包含以下要素：',
19:'**路线假设与操作机制。**明确方案依赖的条件，以及利用哪些界面功能或操作关系推进任务。',
20:'Planner 结合原始任务、当前语义描述、已有路线与交互反馈生成和评估候选方案。路线之间的差异体现在求解前提、操作机制或目标范围上。当某个未知条件影响路线选择时，规划可加入用于确认该条件的 GUI 检查。Solver 根据选定路线与界面观测生成具体动作，执行结果进入下一轮观测与反馈。',
21:'Monitor 对照路线的进展信号分析前后截图，将执行情况描述为取得进展、停滞、不确定或退步，并给出对应证据。Planner 据此决定继续执行、修订步骤、补充观测或切换方向。反馈始终关联原始任务要求，避免将局部操作完成误认为整体目标已经实现。',
22:'路线调整需要区分局部执行问题、尚未完成的目标与路线前提失效。例如，输入未进入预期控件可能需要恢复焦点；修改尚未提交意味着相关目标仍待完成；观测证据反驳了方案依赖的前提，才支持路线假设失效的判断。对持续停滞或已被反驳的路线，Planner 给出诊断依据并评估替代方案，同时保留已经完成且仍然有效的子目标。',
23:'任务内经验保存这一过程中形成的发现、障碍和条件性操作结论，每条记录包含适用条件、相关操作、结论与证据引用。使用这些记录时，规划需核对当前应用、页面、对象和状态是否满足条件，据此选择采用、复核、调整路线或基于新增证据重试。相互冲突的记录保留争议状态，等待后续观测澄清。经验在当前任务内积累，任务结束后不进入跨任务经验库。',
26:'完成核验同样依赖交互证据。进入核验分支后，Critic 比较原始任务要求、当前截图与已执行交互，对缺少支持的条件提出具体 GUI 检查。执行角色获取新观测后，核验过程判断目标对象、请求效果以及必要的作用范围和持久化要求是否得到支持。内部完成判断与基准的官方评分分别处理。',
28:'任务推进既取决于采取什么操作，也取决于何时规划、监测、补证和核验。SAGE 将这些推理角色及其调用关系表示为可修改的工作流图，并利用训练轨迹调整其组织方式：',
30:'其中，$V_k$ 包含 Converter、Planner、Monitor、Solver、Critic 等推理角色，以及证据检索、恢复、动作派发和终止处理等执行节点；$E_k$ 描述节点之间的控制连接；$Γ_k$ 描述分支与激活条件。角色通过执行器维护的状态、路线和证据记录交换信息。',
31:'执行时，工作流根据当前状态选择后续节点：证据不足可进入补证分支，执行异常可触发恢复，完成声明可进入核验。图中的有界循环允许重复必要的推理步骤。每个任务绑定一个确定版本，图结构在任务内保持稳定，分支选择随状态变化。',
32:'**候选工作流生成。**训练阶段按预定检查点收集已完成任务的轨迹。设 $T_k$ 为当前更新实际使用的训练记录，候选生成过程表示为',
34:'$F_θ$ 使用固定语言模型分析当前工作流及轨迹中的协作问题，提出对角色配置、连接关系、分支条件或信息传递方式的修改，得到候选图 $G_k′$。提案需要关联到实际展示的训练记录。学习过程允许保留当前图，未形成结构修改的分析结论可作为后续提案的参考。',
35:'**结构检查与局部试运行。**候选图经过节点类型、连接引用、分支定义和可达性等结构与协议检查后，系统从真实训练轨迹中构造冻结的交互上下文，并核对历史请求前缀。父版本与候选版本从相同的起始上下文分别运行执行器，进行真实模型调用；各自在首次产生 GUI 动作请求时停止，不向环境执行该动作。',
36:'该检查验证候选在给定真实上下文中的协议符合性与局部可执行性。通过规定检查的候选可登记为后续任务的试用版本；检查失败时保留父版本和诊断记录。完整任务上的成功率收益由后续实验评价。',
37:'**最终工作流冻结。**训练结束后，系统冻结最终工作流用于测试。测试任务仍可依据界面反馈调整路线并积累本任务经验，工作流结构不再使用测试轨迹更新。任务内反馈探索和训练期图结构进化由此在不同阶段发挥作用。',
}
for i,text in updates.items():write(original[i],text)
equation(original[3],'e_t=(o_t,a_t,o_{t+1})')
equation(original[10],'z_t=C_θ(g,o_t,B_t,H_t^{sem})=(v_t,Δ_t,Σ_t)')
equation(original[29],'G_k=(V_k,E_k,Γ_k)')
equation(original[33],'G_k′=F_θ(G_k,T_k)')

# Replace the discarded tuple with three readable field groups.
anchor=original[19]
for text in [
 '**目标范围与计划步骤。**界定当前方案作用于哪些对象，以及拟执行的步骤序列。',
 '**进展信号与调整条件。**说明哪些可观察变化支持继续推进，以及出现何种反馈时需要修订、暂停或重新考虑当前路线。']:
    el=deepcopy(original[19]._p);anchor._p.addnext(el)
    from docx.text.paragraph import Paragraph
    p=Paragraph(el,doc._body);write(p,text);anchor=p
for i in [18,24,25]:original[i]._p.getparent().remove(original[i]._p)

for i in [2,9,28,32]:original[i].paragraph_format.keep_with_next=True
for s in ['Title','Heading 1']:
    doc.styles[s].font.color.rgb=RGBColor(0,0,0)
    doc.styles[s].paragraph_format.keep_with_next=True
doc.core_properties.title='SAGE 方法论'
doc.save(OUT)
assert hashlib.sha256(SOURCE.read_bytes()).hexdigest()==source_hash
text='\n'.join(''.join(p._p.xpath('.//*[local-name()="t"]/text()')) for p in doc.paragraphs)
(ROOT/'revised-text.txt').write_text(text,encoding='utf-8')
assert '不是' not in text and '并非' not in text
assert len(doc.element.xpath('.//m:oMathPara'))==4
proof={'source':str(SOURCE),'source_sha256':source_hash,'output':str(OUT),'display_equations':4,'source_preserved':True,'changes':['Remove route six-letter tuple','Remove unused memory update notation','Semantic fields and route fields use short bold lead-ins','Workflow proposal operator P renamed F','Retain source page geometry and styles; preserve native OMML']}
(ROOT/'edit-record.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding='utf-8')
print(OUT)
