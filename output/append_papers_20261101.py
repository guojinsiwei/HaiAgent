import sys, json
from copy import deepcopy
from pathlib import Path
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Pt, RGBColor

sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'15篇论文Contribution中文整理_标题加粗.docx'
DEST=ROOT/'30篇论文Contribution中文整理.docx'
PAPERS=[
('Agent S：通过经验增强规划实现计算机自主操作','2410.08164',[
'提出经验增强的层次规划方法。结合外部知识搜索与内部交互经验，将复杂计算机任务分解为可执行子任务，并通过持续记忆更新积累任务经验。',
'设计面向 GUI 智能体的智能体—计算机接口。利用高层原子操作组织界面交互，使多模态模型能够更准确地完成计算机控制。',
'在 OSWorld 和 WindowsAgentArena 上验证有效性与跨系统泛化能力，并通过组件消融和错误分析考察规划、记忆与接口设计的作用。']),
('Agent S2：通用模型与专用模型协同的计算机操作框架','2504.00906',[
'提出通用模型与专用模型协同的组合式智能体框架，并设计混合定位机制，将不同界面定位能力结合起来，缓解 GUI 元素定位瓶颈。',
'提出主动式层次规划方法。根据新的观察与状态变化，在多个时间尺度上动态细化和更新计划，以适应长程任务中的环境变化。',
'在 OSWorld、WindowsAgentArena 和 AndroidWorld 上验证任务完成表现，通过消融实验分析混合定位与动态规划的贡献。']),
('WebPilot：通过战略探索实现复杂网页任务执行','2408.15978',[
'提出结合全局规划与局部树搜索的多智能体系统。全局层面分解并调整任务计划，局部层面使用适配网页环境的蒙特卡洛树搜索选择动作。',
'设计层次反思与细粒度双维自奖励机制。分别在策略和动作层面反思执行过程，并结合动作有效性与目标潜力评价候选动作，引导后续搜索。',
'在 WebArena 和 MiniWoB++ 上开展比较与消融实验，验证方法在复杂网页环境中的任务成功率，以及不同模型下的适用性。']),
('WebDreamer：利用语言世界模型进行网页规划','2411.06559',[
'提出基于世界模型的网页规划框架。使用语言模型预测候选动作的结果并评价预期收益，在实际执行前进行模拟和决策，减少对真实网页回溯的依赖。',
'提出可扩展的世界模型数据合成与训练流程，训练专用模型 Dreamer-7B，以较小模型支持网页状态预测和规划。',
'在 VisualWebArena、Online-Mind2Web 和 Mind2Web-Live 上验证规划效果与效率；专用世界模型取得与 GPT-4o 相近的表现，并分析其相对反应式方法和树搜索的收益。']),
('AgentOccam：通过观察与动作空间对齐增强网页智能体','2410.13825',[
'提出面向语言模型能力的网页观察表示优化方法。移除冗余和无关元素，重组网页内容，使智能体获得更精简且保留关键信息的观察。',
'重新设计动作空间，减少非必要交互，并引入分支和剪枝规划动作，使智能体能够以规划树组织导航过程和筛选历史轨迹。',
'在 WebArena 和 WebVoyager 的确定答案任务子集上验证效果，说明观察与动作空间设计能够在简洁的零样本工作流中提升任务成功率。']),
('DynaSaur：突破预定义动作集合的语言智能体','2411.01747',[
'提出能够动态创建和组合动作的智能体框架。将动作表示为通用编程语言中的可执行函数，使智能体按任务需要扩展自身操作能力。',
'设计生成动作的积累与检索机制。保存执行成功的动作，基于函数说明检索已有能力，并在后续任务中复用或组合，支持动作空间持续扩展。',
'在 GAIA 上评估开放式任务求解能力，通过对比与分析实验验证动态动作生成、历史动作复用及人工预定义动作的影响。']),
('Agent Q：融合搜索、自我评价与偏好学习的网页智能体','2408.07199',[
'提出由蒙特卡洛树搜索和自我评价共同引导的网页探索方法。利用模型对中间节点的反馈补充稀疏的最终奖励，改善长程决策中的动作选择。',
'提出利用搜索轨迹进行偏好学习的方法。结合过程反馈与分支最终成功情况构造节点级偏好，通过直接偏好优化学习成功和失败经验。',
'在 WebShop 与真实预约网站上验证效果，比较行为克隆、强化学习及推理时搜索等设置，展示自主经验学习对任务成功率的提升。']),
('AutoManual：通过交互学习自动构建环境操作手册','2405.16247',[
'提出由规划与规则构建智能体交替协作的在线环境学习框架。通过可执行代码与环境交互，用结构化规则管理环境知识，并将规则整理为可复用操作手册。',
'提出案例条件化提示策略。根据轨迹中的具体情况区分知识缺失与规则执行问题，引导规则构建智能体有针对性地更新相关规则，减少规则管理中的幻觉。',
'在 ALFWorld 和 MiniWoB++ 上验证效果，从单个示范出发生成操作手册，并通过比较与分析实验评估手册对任务完成表现的帮助。']),
('AdaPlanner：依据环境反馈自适应修正计划','2305.16653',[
'提出显式闭环规划方法。规划器为子目标预测环境反馈，修正器区分符合预期与偏离预期的反馈，通过计划内和计划外修正自适应调整执行过程。',
'设计代码式规划提示与技能发现机制。以结构化代码表达计划，并将成功计划保存为可复用示例，降低规划幻觉和任务示范需求。',
'在 ALFWorld 和 MiniWoB++ 上验证成功率与样本效率，相较已有基线以更少示范获得更好的任务完成表现，并分析反馈修正和经验复用的作用。']),
('Voyager：具备持续探索与技能积累能力的具身智能体','2305.16291',[
'提出由自动课程驱动的开放式探索方法。根据智能体当前能力和环境状态持续提出探索目标，使其在 Minecraft 中自主扩展知识与技能。',
'设计可执行代码技能库及迭代改进机制。存储、检索和组合已有技能，并利用环境反馈、执行错误和自我验证持续改进生成程序。',
'通过 Minecraft 中的探索、技能获取和迁移任务验证效果，比较发现物品、探索距离及关键技术解锁等表现，并检验技能库在新世界中的复用能力。']),
('AutoGuide：自动生成并选择适用当前情境的行动指南','2403.08978',[
'提出从离线交互经验中自动提取情境相关指南的方法。结合情境识别与指南提取，将成功和失败轨迹中的经验归纳为明确适用条件的自然语言知识。',
'设计执行时的指南选择机制。依据当前交互轨迹识别情境，选择与当前决策相关的指南并注入动作生成过程，控制历史经验的适用范围。',
'在 ALFWorld、WebShop、WebArena 及真实网页任务上验证效果，并通过消融和域外任务分析考察情境识别、指南选择与知识泛化能力。']),
('CLIN：通过持续记忆更新实现任务适应与泛化','2310.10134',[
'提出以因果抽象为内容的语言智能体记忆机制。从交互反馈中归纳动作与结果之间的关系，并随新经验持续更新记忆，支持同一任务中的快速适应。',
'设计跨任务的元记忆机制。汇总不同任务尝试中的有效经验，提取更具普适性的知识，支持向新任务和新环境迁移。',
'在 ScienceWorld 中评估反复尝试、任务迁移与环境迁移，验证持续记忆更新和元记忆对适应速度与泛化表现的作用。']),
('ADaPT：根据执行能力按需分解复杂任务','2311.05772',[
'提出按需递归任务分解算法。由执行器尝试完成当前任务，仅在执行器无法完成时调用规划器进一步分解，使任务粒度适应实际执行能力。',
'设计规划器与执行器递归协作的控制流程。根据子任务执行反馈继续细化未完成部分，在多层分解中组织后续执行，适应不同模型能力和任务复杂度。',
'在 ALFWorld、WebShop 和 TextCraft 上验证成功率，通过多层分解消融及不同执行模型实验分析按需分解的作用和适应性。']),
('Self-RAG：通过自我反思联合学习检索与生成','2310.11511',[
'提出联合检索、生成与自我评价的训练框架。通过反思标记让单个语言模型按需触发检索，并评价检索内容及生成结果的相关性、支持性与质量。',
'设计由反思标记引导的可控解码方法。利用片段级束搜索和反思分数调整候选输出选择，在推理时控制检索频率及生成内容的证据支持要求。',
'在包含推理与长文本生成的六类任务上验证质量、事实性和引用准确性，并通过消融及人工分析考察反思训练与可控解码的作用。']),
('CRAG：通过检索质量评估实现纠正式检索增强生成','2401.15884',[
'提出可插拔的纠正式检索增强生成方法。使用轻量检索评估器判断已有文档的质量，并依据评估结果触发不同知识获取行为，必要时引入网页搜索。',
'设计文档分解与重组算法。将检索内容拆分后筛选相关知识，再重组供生成模型使用，以减少无关信息对回答的干扰。',
'在覆盖短文本与长文本生成的四个数据集上验证效果，比较不同检索质量和基础方法下的表现，分析检索评估及知识精炼对鲁棒性的作用。']),
]

def hyperlink(p,text,url):
    h=OxmlElement('w:hyperlink')
    h.set(qn('r:id'),p.part.relate_to(url,RT.HYPERLINK,is_external=True))
    r=OxmlElement('w:r');pr=OxmlElement('w:rPr')
    fonts=OxmlElement('w:rFonts')
    for k in ['ascii','hAnsi','eastAsia','cs']:fonts.set(qn('w:'+k),'微软雅黑')
    pr.append(fonts)
    for name,attrs in [('b',{}),('bCs',{}),('color',{'val':'000000'}),('sz',{'val':'22'}),('szCs',{'val':'22'})]:
        x=OxmlElement('w:'+name)
        for k,v in attrs.items():x.set(qn('w:'+k),v)
        pr.append(x)
    r.append(pr);t=OxmlElement('w:t');t.text=text;r.append(t);h.append(r);p._p.append(h)

doc=Document(SOURCE)
before=[p.text for p in doc.paragraphs]
old_xml=[p._p.xml for p in doc.paragraphs]
for idx,(title,aid,items) in enumerate(PAPERS):
    p=doc.add_paragraph()
    p.paragraph_format.keep_with_next=True
    p.paragraph_format.keep_together=True
    p.paragraph_format.space_before=Pt(12)
    hyperlink(p,title,'https://arxiv.org/abs/'+aid)
    p=doc.add_paragraph('Contribution')
    p.paragraph_format.keep_with_next=True
    for j,item in enumerate(items):
        p=doc.add_paragraph(f'{j+1}. {item}')
        p.paragraph_format.keep_together=True
        p.paragraph_format.keep_with_next=j<2
        for r in p.runs:
            r.font.name='微软雅黑';r.font.size=Pt(11);r.font.color.rgb=RGBColor(0,0,0)
            r._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'),'微软雅黑')
doc.core_properties.title='30篇论文Contribution中文整理'
doc.core_properties.comments='新增15篇依据原论文的方法与实验归纳为三条中文贡献；个别原文包含更多条目，已合并。新增标题链接至原文。'
doc.save(DEST)
check=Document(DEST)
assert [p.text for p in check.paragraphs[:len(before)]]==before
assert [p._p.xml for p in check.paragraphs[:len(before)]]==old_xml
assert len(PAPERS)==15 and all(len(p[2])==3 for p in PAPERS)
assert sum(p.text=='Contribution' for p in check.paragraphs)==30
assert len(check.paragraphs)==150
assert len({t.split('：')[0] for t,_,_ in PAPERS})==15
(ROOT/'new15_sources_20261101.json').write_text(json.dumps([{'title':t,'url':'https://arxiv.org/abs/'+a,'contributions':i} for t,a,i in PAPERS],ensure_ascii=False,indent=2),encoding='utf-8')
print(DEST)
print('Verified: original 75 paragraphs preserved; 15 papers appended; 30 Contribution blocks, 90 contribution items.')
