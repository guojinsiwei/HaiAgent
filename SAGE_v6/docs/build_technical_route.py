from pathlib import Path
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

OUT = Path(__file__).parent
doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.5), Inches(11)
sec.top_margin = sec.bottom_margin = Inches(.72)
sec.left_margin = sec.right_margin = Inches(.8)
for name in ['Normal','Title','Heading 1','Heading 2']:
    s=doc.styles[name]
    s.font.name='宋体' if name=='Normal' else '黑体'
    s._element.rPr.rFonts.set(qn('w:eastAsia'),s.font.name)
    s.font.color.rgb=RGBColor(0,0,0)
doc.styles['Normal'].font.size=Pt(11)
doc.styles['Normal'].paragraph_format.line_spacing=1.22
doc.styles['Normal'].paragraph_format.space_after=Pt(7)
doc.styles['Title'].font.size=Pt(23)
doc.styles['Heading 1'].font.size=Pt(17)
doc.styles['Heading 2'].font.size=Pt(12)
def p(t): doc.add_paragraph(t)
def h(t): doc.add_heading(t,2)
def page(t): doc.add_page_break(); doc.add_heading(t,1)
def table(headers,rows,widths):
    t=doc.add_table(rows=1, cols=len(headers)); t.autofit=False
    for c,w in zip(t.columns,widths): c.width=Inches(w)
    for c,v in zip(t.rows[0].cells,headers): c.text=v
    for row in rows:
        for c,v in zip(t.add_row().cells,row): c.text=v
    for i,row in enumerate(t.rows):
        for c,w in zip(row.cells,widths):
            c.width=Inches(w)
            pr=c._tc.get_or_add_tcPr(); borders=OxmlElement('w:tcBorders')
            for side in ['top','left','bottom','right']:
                el=OxmlElement('w:'+side);el.set(qn('w:val'),'single');el.set(qn('w:sz'),'4');el.set(qn('w:color'),'D9D9D9');borders.append(el)
            pr.append(borders)
            if i==0:
                sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'E8EEF3');pr.append(sh)
            for pa in c.paragraphs:
                pa.paragraph_format.space_after=Pt(5);pa.paragraph_format.space_before=Pt(5)
                for run in pa.runs: run.font.size=Pt(10);run.bold=(i==0)
    doc.add_paragraph().paragraph_format.space_after=Pt(0)

doc.add_heading('SAGE 项目技术路线',0)
table(['文档属性','内容'],[
 ('整理日期','2026 年 11 月 25 日'),
 ('当前研究实现','SAGE_v6  独立包 sage6  协议修复版本 6.0.1'),
 ('对照版本','SAGE v4 与 SAGE_v5'),
 ('依据','本地实现代码、实验协调器与本次服务器核查记录')],[1.2,5.7])
p('SAGE 面向桌面 GUI 任务，研究如何利用真实执行轨迹，逐步改进多角色协作工作流。当前路线保留 Converter、Planner、Solver、Monitor、Critic 五个角色，将可学习范围从角色调度扩大到条件分支、角色策略、证据使用和角色内部执行流程。在保证任务完成质量的前提下，减少无效推理、重复操作和不必要的上下文传输。')
p('系统采用固定解释器执行可进化的工作流数据。模型提出候选工作流，静态校验器约束接口与权限，真实任务配对验证决定是否接受更新。当前学习改变工作流和策略配置，不更新基础模型权重。')
h('版本演进')
table(['版本','定位与主要变化'],[
 ('SAGE v4','服务器已评测的 SAGE 3.0.3 更名归档，作为成熟工作流基线；保留历史源码身份与结果。'),
 ('SAGE_v5','扩大到子目标驱动的条件流程与关键证据记忆，联合调整角色策略和上下文选择。'),
 ('SAGE_v6','在五角色框架内加入可进化的局部程序，以及子目标拆分、合并与依赖调整。')],[1.2,5.7])
p('本文以 v6 的实际实现为主。已存在接口、实际发生的策略激活，以及实验收益是三个不同层次；文档分别说明，避免把功能可用直接等同于效果已经得到证明。')

page('一 运行架构与五角色协作')
p('运行时围绕原始任务、当前桌面、子目标状态和历史证据推进。Environment 提供截图与动作执行，Model 提供角色响应，Session 统一发起和计量模型请求，Episode 负责调度、状态更新、动作执行与终止。工作流数据通过 Workflow 校验后交给固定解释器运行。')
table(['角色','职责'],[
 ('Converter','提取原始义务与明确约束，初始化稳定目标标识；原题继续作为权威依据。'),
 ('Planner','提出 GUI 路径，结合失败路线和检查点重规划；v6 中可调整子目标结构。'),
 ('Solver','依据当前状态输出动作；经过固定动作解析器校验后，才允许操作桌面。'),
 ('Monitor','判断实际进展，维护目标状态与证据，触发重规划或恢复。'),
 ('Critic','从原题独立生成核验标准，结合实际展示的截图审核完成或不可行声明。')],[1.2,5.7])
h('默认协作流程')
p('开始任务：Converter → Planner → Solver。正常推进：Monitor → 按 replan 信号选择是否调用 Planner → Solver。恢复执行：Monitor → Planner → Solver。提交完成声明：Critic 独立核验；未通过时将反馈带回后续执行。')
p('上述流程是初始模板。学习可以改变各入口内部的合法角色节点、条件和跳转，但必须保留五角色，开始入口必须提取原始义务，完成入口必须由 Critic 审核。Solver 与 Critic 作为对应路径的终端角色，由运行时接续执行。')
h('运行时的故障控制')
p('重复动作检测结合动作与屏幕状态，记录失败路径并触发恢复；连续恢复仍无进展时按明确状态结束。动作解析、官方评分、每题调用和执行上限由固定基础设施掌握，学习候选不能自行替换。截图变化只作为状态信号，不能单独证明任务已经取得有效进展。')

page('二 扩大自进化范围的实现')
p('v6 采用两层控制结构。外层决定何时调用哪个角色，内层决定角色正式给出响应之前是否需要诊断、查找证据或调整子目标。两层均使用结构化候选数据，便于校验、比较、版本化和复现实验。')
table(['可进化部分','实现内容'],[
 ('全局条件流程','begin、advance、recover、finish 四个入口；节点包含 role、when、yes、no。'),
 ('角色局部程序','节点包含 op、when、yes、no、error；支持条件分支、错误分支和有界循环。'),
 ('角色策略','为各角色提供长度受限的策略文本，影响求解与协作方式。'),
 ('证据与上下文','选择最近帧、里程碑帧容量，以及各角色使用的计划、目标、历史与失败信息。'),
 ('进展信号','调整停滞与视觉状态阈值，改变重规划和恢复触发时机。')],[1.4,5.5])
h('局部程序的四种操作')
p('reason 生成结构化诊断、下一步建议和证据引用；select_evidence 从存档中选择最多四张截图，运行时读取真实图像后提供给后续步骤；revise_goals 修改子目标结构，仅 Planner 拥有该权限；invoke 执行角色原本的输出协议，作为局部流程终点。默认每个角色只有一个 invoke 节点，额外步骤由学习候选引入。')
p('局部流程每个角色最多十二个节点、一次最多十六次节点跳转。校验器检查节点权限、边界、可达性和终点可达性；解释器记录每次实际激活与错误分支。因此可以直接检验候选新增机制是否真正被执行。')
h('子目标调整与完成约束')
p('Planner 可以把叶目标拆成二至六个子目标，合并二至六个同父叶目标，或者改变目标依赖。原始义务保留为不可修改的根，依赖必须无环；整组修改以事务方式提交，非法修改整体回滚，受影响的完成状态和证据失效。结构保护已经实现，语义上是否完整覆盖原始义务仍需要 Critic 和官方评分共同检验。')

page('三 经验利用与 Token 效率')
h('任务内部的证据记忆')
p('运行时保存有限的最近截图与绑定目标的里程碑证据，并记录失败动作、失败路线和完成核验反馈。角色按工作流选择上下文字段；原始任务持续保留，避免摘要逐轮漂移。关键截图可按需重新展示，从而支持长任务核验，同时控制反复传入完整历史的开销。')
p('证据引用受到实际展示约束。6.0.1 对“引用了已存档但本次未展示的截图”增加一次有界处理：取出真实截图，重新发起诊断并严格复核引用。该步骤计入项目调用与 Token。未知引用、无效 JSON 等其他协议错误仍可能失败，当前真实轨迹表明协议稳定性仍需改进。')
h('跨任务的经验引导学习')
p('evolution.experience 只接收训练轨迹，从调度、动作效果、子目标、完成拒绝、协议错误和局部操作中提取关键片段，保留任务、真实 policy_id、评分与 Token。候选生成器读取当前工作流、这些经验和历史评审，输出 workflow 与机制假设 hypothesis。经验通过候选策略沉淀到后续执行。当前实现不包含一个任意扩张、自动检索所有历史题目的通用知识库。')
h('成本降低来自减少无效工作')
p('主要路径是按条件减少冗余角色调用、按角色选择上下文、保留关键证据以减少历史重传，以及利用失败反馈减少重复操作。扩大进化空间也可能增加诊断和检索调用，因此 Token 降低属于待验证目标，不能由架构直接保证。')
p('现有接受规则要求候选总评分和完整成功数均不下降，同时满足总评分提高或 Token 降低。这个质量优先规则允许以更高成本换取更高成功率。v6 已有一次验证接受更新出现 8→11/18 的成功数提升，同时 Token 从 2,906,562 增至 5,137,853，增加约 76.8%。这说明当前选择机制尚未形成严格的成本收益约束。')
h('维护费用单独核算')
p('维护层仅修正动作或角色回复的表示格式，保持原意、参数和核验结论；不能规划新动作或伪造证据。方法角色、局部推理和证据重检均属于项目成本。报告分别列出项目执行成本、学习与配对验证成本、维护成本以及工程失败成本；比较有效尝试时保留被排除尝试的独立账目。')

page('四 学习验证与冻结测试')
p('当前实验使用 OSWorldVerified，共同划分为 93 道训练题、36 道验证题池和 66 道历史测试题。训练集的两道 Google Drive 题已按授权替换为非网盘题，三组采用相同题单。每轮最多八道训练题，最后一轮五道，共十二轮；每轮从验证池取十八道题进行父工作流与候选的配对执行，即每组最多三十六次验证执行。')
h('完整学习闭环')
p('训练执行与官方评分 → 提取有效训练经验 → 生成候选和机制假设 → schema 与权限检查 → 同条件配对验证 → 按评分和 Token 接受或拒绝 → 保存选中工作流与审计记录 → 继续下一训练批次。累计完成九十三道有效训练后冻结工作流，进入历史测试集评估。缺失或工程失败的尝试不能直接作为有效训练结果。')
p('学习从默认五角色模板开始，v6 局部程序从单 invoke 开始。实验迁移时导入的既有轨迹保留实际策略身份，协调器明确将其作为历史经验；这些数据包含不同历史策略生成的轨迹。因此当前实验应描述为“默认模板起步、接续历史训练轨迹的工作流学习”，不能将全部训练轨迹称为当前父策略重新采集。')
table(['配置','当前设置'],[
 ('模型与账户','GLM 5.3 Flash，low reasoning，TaoToken TokenPlan'),
 ('随机性','任务与学习顺序固定种子 2302；环境 reset 种子 0'),
 ('每题限制','50 次 GUI 动作、150 次项目调用、7200 秒'),
 ('并发','v4 与 v5 合计 15 个任务位，v6 为 4 个；共享 15 个模型请求位'),
 ('预算与维护','本批累计预算上限取消；维护每错误最多 2 次，每题最多 8 次调用')],[1.4,5.5])
h('效果结论的适用范围')
p('截至本次已核查记录，v4 和 v5 各接受两次更新，v6 接受一次更新，正式冻结测试尚未完成。验证集重复参与候选选择，不能作为独立泛化证据；六十六道历史测试题此前参与人工诊断，适合报告历史回归。若用于论文的独立泛化结论，还需要固定未参与开发的数据和明确的训练暴露说明。')

page('五 工程边界与后续验证重点')
h('模块职责与接入方式')
table(['模块','接口责任'],[
 ('workflow.py 与 procedures.py','工作流 schema、节点权限与固定解释器；v6 使用 schema 2，拒绝隐式载入 v5 schema 1。'),
 ('memory.py 与 runtime.py','目标与证据生命周期、角色调度、重复控制和完成核验。'),
 ('interfaces.py 与 session.py','Model.complete 与 Environment.observe/execute；统一请求、期限和成本计量。'),
 ('actions.py 与 experiment.py','动作合法性、真实环境准备、官方评分和最终资源清理。'),
 ('evolution.py 与 experiments','经验提取、候选评审，以及实际批量学习、迁移和恢复协调。')],[2.3,4.6])
p('v4 归档、v5 与 v6 独立保存源码、工作流、检查点和结果。v6 的基础 GUI 与模型传输模块来自已审计 v5 的独立快照，运行时不导入 sage3 或 sage5；共享部分集中在原生环境、资源门控和计费基础设施。项目保留 SOURCE-LINEAGE 与策略哈希来追溯来源。')
p('当前结构具有适配器接入基础，但完整外挂需要宿主提供截图、动作接口、使用量及必要的调用控制点。接入开源 Agent 时可在适配层实现；对于只暴露整段任务入口的封闭 Agent，角色内部流程和逐步证据控制会受限。当前 v6 批量实验使用自身五角色运行时，尚不能据此宣称已无改动增强任意官方 Agent。OpenCUA 是项目早期选定的 GUI Agent 基座方向；当前这批实验的直接执行证据来自本项目运行时与原生 OSWorld 环境。')
h('接下来需要证明什么')
p('重点验证新增局部程序是否在真实轨迹中稳定激活、是否减少关键失败，以及收益是否值得额外 Token。机制消融应使用共同题单与资源限制，比较固定模板、仅全局进化、全局加局部进化，并分别关闭证据检索或目标调整。最终同时报告成功率、每题 Token、每成功题成本、调用次数和学习总成本，避免单一数字掩盖取舍。')
h('代码与记录索引')
p('本地依据：releases/SAGE_v4、SAGE_v5、SAGE_v6/src/sage6 和 SAGE_v6/experiments/campaign.py。README 的旧步长已过时，本文采用协调器的八题设置。')
p('服务器实验根均位于 /data/share/lizh639/ 下，目录名为 sage-v4-v5-learning-step8-20261125 和 sage-v6-protocol601-step8-20261125。进度查 status.json、grade.json 和 events.jsonl；候选与接受依据查 search 下各轮的 proposal.json 和 review.json。')
footer=sec.footer.paragraphs[0]; footer.alignment=2
r=footer.add_run('SAGE 技术路线  ·  '); r.font.size=Pt(9)
f=OxmlElement('w:fldSimple');f.set(qn('w:instr'),'PAGE');footer._p.append(f)
for root in [doc.styles.element,doc._element]:
    for border in list(root.iter(qn('w:pBdr'))): border.getparent().remove(border)
path=OUT/'SAGE技术路线_20261125.docx';doc.save(path)
print(path.resolve())
