from pathlib import Path
from copy import deepcopy
import ast
import re
import json
import hashlib
from docx import Document
from docx.shared import Pt
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / 'sage-method-revised-20261113' / 'SAGE中文方法论修订稿.docx'
OUT = ROOT / 'SAGE中文方法论叙述优化版.docx'
source_hash = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
doc = Document(SOURCE)
original = list(doc.paragraphs)
assert len(original) == 37
assert original[7].text == '3.2 任务导向的视觉—语义转换'
assert original[26].text == '3.4 轨迹驱动的角色工作流进化'

# Reuse only the existing authoring helpers, without running the earlier edit.
helper_path = ROOT.parent / 'sage-method-revised-20261113' / 'revise.py'
tree = ast.parse(helper_path.read_text(encoding='utf-8'))
helpers = ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in {'mr', 'expr', 'clear', 'write'}], type_ignores=[])
exec(compile(helpers, str(helper_path), 'exec'), globals())

before_xml = [p._p.xml for p in original]
equations_before = [p._p.xml for p in original if p._p.xpath('./m:oMathPara')]
assert len(equations_before) == 4

updates = {
5: 'SAGE 围绕状态理解、路线选择与执行反馈组织任务求解。系统将截图和已执行交互整理为任务相关的语义描述，据此提出求解路线并生成具体操作。新的界面观测用于判断操作是否带来预期进展，支持继续执行、局部恢复或路线调整；当出现完成声明时，系统进一步核对任务要求与交互证据。任务内经验记录已获得的发现及其适用条件，为后续探索提供依据。',
6: '上述过程由工作流图 $G_k$ 组织，其中 $k$ 表示工作流版本。单个任务内，图结构保持固定，系统根据当前状态选择相应分支，路线和任务内经验随交互更新。训练阶段利用已完成任务的轨迹提出候选工作流，经检查后决定是否在后续任务中采用。任务内的路线调整应对当前执行反馈，训练期的图结构更新改进后续任务的推理组织方式；底层模型参数 $θ$ 始终固定。',
8: '任务规划需要知道当前具备哪些条件、操作改变了什么，以及哪些结果仍未确认。GUI 截图包含控件、文本、布局和外观变化，这些信息需要结合任务目标才能形成对求解有用的状态描述。SAGE 的视觉—语义转换模块（Converter）将当前观测与已执行交互整理为可回查的结构化事实，为后续探索提供依据。',
9: '设 $B_t$ 为当前待转换的交互记录，$H_t^{sem}$ 为已有语义记录。转换过程的输入输出关系表示为',
13: '**证据绑定的交互变化。**$Δ_t$ 将已执行操作与真实前后截图绑定，记录可见变化、相关的未变化属性及无法确认的效果。操作意图和观测结果分别保留：例如，保存按钮的点击记录表明该点击已执行，文件是否持久化仍需相应证据。变化记录引用原始交互与截图标识，供后续规划和核验回查。',
15: '这一转换过程保留视觉事实、变化与未知项，进展判断和路线选择在后续探索中完成。原始截图与语义描述同时保留，分别支持控件定位、视觉核验与任务层面的推理。',
21: '候选路线结合原始任务、当前语义描述、已有方案与交互反馈形成，并在求解前提、操作机制或目标范围上体现不同选择。当某个未知条件影响路线选择时，方案中可加入用于确认该条件的 GUI 检查。选定路线结合当前界面观测落实为具体动作，执行后获得的新观测进入反馈过程。',
22: '执行反馈对照路线的进展信号分析前后截图，将推进情况描述为取得进展、停滞、不确定或退步，并给出对应证据。这些判断用于决定继续执行、修订步骤、补充观测或切换方向。反馈始终关联原始任务要求，避免将局部操作完成误认为整体目标已经实现。',
23: '路线调整需要区分局部执行问题、尚未完成的目标与路线前提失效。例如，输入未进入预期控件可能需要恢复焦点；修改尚未提交意味着相关目标仍待完成；观测证据反驳了方案依赖的前提，才支持路线假设失效的判断。持续停滞或已被反驳的路线触发进一步诊断与替代方案评估，已经完成且仍然有效的子目标继续保留。',
25: '完成核验关注原始任务要求是否已有充分证据支持。出现完成声明后，系统对照任务要求、当前截图与已执行交互，对缺少支持的条件提出具体 GUI 检查，并结合新增观测核对目标对象、请求效果及必要的作用范围和持久化要求。该过程与执行中的进展监测分工明确：路线取得进展可以支持继续推进，任务结束还需要完成条件得到支持。内部完成判断与基准的官方评分分别处理。',
27: '任务推进既取决于采取什么操作，也取决于何时规划、监测、补证和核验。SAGE 将前述功能分配给具有明确职责的推理角色，通过工作流图组织其调用与信息交换，并利用训练轨迹调整这种组织方式：',
29: '其中，$V_k$ 包含推理角色，以及证据检索、恢复、动作派发和终止处理等执行节点；$E_k$ 描述节点之间的控制连接；$Γ_k$ 描述分支与激活条件。节点通过执行器维护的状态、路线和证据记录交换信息。',
30: '图中的连接与激活条件决定当前需要调用哪些节点，各步骤可经过不同的分支。证据不足可进入补证分支，执行异常可触发恢复，完成声明可进入核验；有界循环允许重复必要的推理步骤。每个任务绑定一个确定版本，图结构在任务内保持稳定，实际经过的分支随状态变化。',
}

for i, text in updates.items():
    write(original[i], text)

# Present the role inventory once, alongside the graph that schedules it.
role_text = '五类推理角色按职责分工：Converter 整理界面事实与交互变化，Planner 生成和修订求解路线，Solver 结合路线与截图生成具体动作。反馈处理分为两个层次：Monitor 判断当前路线的推进情况，为继续、恢复或重规划提供依据；Critic 核对完成声明与原始任务要求，指出仍需补充的证据。'
el = deepcopy(original[29]._p)
original[29]._p.addnext(el)
role_paragraph = Paragraph(el, doc._body)
write(role_paragraph, role_text)

doc.core_properties.title = 'SAGE 方法论'
doc.save(OUT)
check = Document(OUT)
assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == source_hash
assert [p._p.xml for p in check.paragraphs if p._p.xpath('./m:oMathPara')] == equations_before
assert all(original[i]._p.xml == before_xml[i] for i in range(len(original)) if i not in updates)
text = '\n'.join(''.join(p._p.xpath('.//*[local-name()="t"]/text()')) for p in check.paragraphs)
assert len([p for p in check.paragraphs if p.style.name == 'Heading 1']) == 4
pre_workflow = text.split('3.4 轨迹驱动的角色工作流进化')[0]
assert pre_workflow.count('Converter') == 1
assert all(name not in pre_workflow for name in ['Planner', 'Solver', 'Monitor', 'Critic'])
assert all(word not in text for word in ['伪代码', 'Algorithm 1', '不是', '并非'])
(ROOT / 'revised-text.txt').write_text(text, encoding='utf-8')
(ROOT / 'VERIFY.json').write_text(json.dumps({
    'source': str(SOURCE), 'output': str(OUT),
    'source_sha256': source_hash,
    'output_sha256': hashlib.sha256(OUT.read_bytes()).hexdigest(),
    'unchanged_source': True, 'unchanged_standalone_equations': 4,
    'preserved_sections': 4, 'edited_paragraphs': sorted(updates),
    'new_paragraphs': 1, 'unaltered_paragraphs_verified': True,
    'narrative': 'state understanding, route selection, execution feedback; role mapping concentrated in section 3.4',
    'visual_qa': 'pending'
}, ensure_ascii=False, indent=2), encoding='utf-8')
print(OUT)
print('Verified: four sections, four original equations, unchanged source, roles consolidated.')
