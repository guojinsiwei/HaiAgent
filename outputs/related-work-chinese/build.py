from pathlib import Path
from docx import Document
from docx.shared import Inches,Pt,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH

OUT=Path(__file__).resolve().parent
doc=Document();sec=doc.sections[0]
sec.page_width=Inches(8.5);sec.page_height=Inches(11)
sec.top_margin=Inches(.85);sec.bottom_margin=Inches(.8);sec.left_margin=sec.right_margin=Inches(.9)
def font(style,east,size,bold=False):
 s=doc.styles[style];s.font.name='Times New Roman';s.font.size=Pt(size);s.font.bold=bold;s.font.color.rgb=RGBColor(0,0,0)
 s.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),east)
font('Normal','宋体',11)
font('Title','黑体',18,True)
font('Heading 1','黑体',13,True)
n=doc.styles['Normal'].paragraph_format;n.line_spacing=1.35;n.space_after=Pt(6);n.first_line_indent=Pt(22);n.widow_control=True
for name in ['Heading 1','Title']:
 f=doc.styles[name].paragraph_format;f.first_line_indent=Pt(0);f.keep_with_next=True;f.space_before=Pt(12);f.space_after=Pt(7)
t=doc.add_paragraph('相关工作',style='Title');t.alignment=WD_ALIGN_PARAGRAPH.CENTER

sections=[('测试时搜索与失败恢复',[
'图形界面智能体需要在执行过程中处理动作失效、界面变化与目标理解偏差。围绕这些问题，已有研究从扩大测试时搜索空间和利用交互反馈调整执行过程两个方向展开。搜索方法通过生成更多候选动作或完整轨迹增加找到可行解的机会，恢复方法则根据当前轨迹中的观察修订后续决策。两类方法可以结合使用，其比较需要同时考虑反馈的作用位置、额外执行开销和环境恢复条件。',
'Agent S3及其相关研究将单次执行器的能力改进与多轨迹扩展结合起来。Behavior Judge读取动作及前后截图，将执行过程组织为行为叙事，并据此比较多个候选轨迹，以选择更可能完成任务的一次执行[1]。这种方式利用整条轨迹中的行为证据进行结果选择，候选集由已经执行的尝试构成。Tree Search for Language Model Agents则在任务执行过程中扩展动作前缀，通过环境观察与价值估计选择后续分支[2]。这些方法说明，测试时增加推理与交互预算可以形成更丰富的候选空间，同时也引出了如何访问和恢复分支状态、如何分配搜索预算等问题。',
'对于单条执行轨迹，当前任务历史本身也能提供恢复依据。Agent S3保留动作历史与观察上下文，并通过反思将上一动作和整体轨迹的反馈传递给后续动作生成器[1]。VLAA-GUI进一步设置完成验证与循环中断机制，要求完成声明具有可见界面证据，并在重复失败或屏幕状态反复出现时推动交互方式或策略调整[3]。因此，轨迹反思、循环检测和策略切换已经构成GUI执行的重要组成部分，相关比较需要说明智能体依据哪些证据、在何种时机改变当前执行策略。',
'本文关注失败反馈如何影响当前求解路线的保留与修订。我们将路线表示为带有前提、预期进展和放弃条件的求解假设，并结合动作前后截图与控制器回执判断反馈的含义。例如，失焦造成的点击无效可以支持修复当前操作，而完整展开的菜单中缺少目标入口则会削弱当前路线的前提。与多轨迹结果选择和动作分支搜索相比，本文主要考察同一次执行中如何解释已经获得的环境反馈，以及这些反馈怎样支持局部修复、补充观察与路线切换。']),
('题内经验与跨任务记忆',[
'交互经验能够以多种形式影响智能体决策，包括保留当前轨迹、生成反思文本、检索历史案例，以及复用已经归纳的操作流程。理解这些机制需要同时考虑经验的来源、保存周期和使用时机。当前任务的历史与反思可以直接指导后续步骤；跨任务记忆则将过去执行中获得的知识提供给新的任务。经验在执行途中被调用，也不意味着这些经验一定生成于当前任务。',
'Reflexion将评价反馈转化为自然语言反思，并在后续尝试中将其提供给Actor，使智能体在冻结模型权重的条件下利用先前试次的经验[4]。早期Agent S通过整题叙事和子任务经验支持分层规划与执行，同时结合当前轨迹反思调整操作[5]。Agent Workflow Memory进一步从轨迹中归纳可复用的操作流程，并研究离线归纳与在线积累两种使用方式[6]。这些工作分别展示了试次级反思、分层经验检索和流程复用的价值，其经验单位及跨任务使用方式有所不同。本文将早期Agent S的检索机制与当前Agent S3的轨迹反思分别讨论，避免将不同版本的设计合并为同一机制。',
'ExpSeek将经验利用的重点推进到执行过程中的介入时机。它利用步级生成熵估计不确定性，在触发条件满足时引入经验指导，使经验能够随当前上下文进入推理过程[7]。这为分析“何时需要经验帮助”提供了一个比较角度。本文依据已经发生的界面变化及其与路线预期之间的关系判断是否需要干预，关注环境证据与本题已有经验如何共同影响后续操作。两种方式分别提供了模型内部不确定性与外部交互反馈驱动经验介入的思路。',
'在本文中，题内经验被组织为包含适用条件、经验结论、例外和来源步骤的记录，并在每道题开始时重置。后续决策既可以复用这些记录，也需要结合新观察检查其条件是否成立。与直接保留轨迹或注入反思文本相比，这种表示将经验的适用边界和证据来源显式保留下来。Agent S3和VLAA-GUI因而构成任务内反思与恢复层面的直接对照，而显式条件经验的作用需要通过是否启用该机制的消融实验进一步检验。跨任务经验作为独立的可选来源，应与题内经验的效果分别评估。']),
('工作流优化与自进化',[
'智能体还可以利用任务评价改进自身的推理组织方式。ADAS通过Meta Agent Search让元智能体读取既有设计档案及评价反馈，以代码生成新的智能体设计，搜索空间能够涵盖提示组合、工具调用和工作流结构[8]。AFlow将由模型调用和操作组件构成的工作流表示为代码，利用蒙特卡洛树搜索选择已有候选，并通过代码修改与任务执行反馈逐步更新搜索经验[9]。两者都以可执行的智能体或工作流为优化对象，其评价结果参与后续设计提案与候选选择。',
'GPTSwarm从计算图角度统一表示模型调用和数据处理，将节点视为操作、将边视为信息传递关系，并分别优化节点提示与图连接[10]。因此，通过图结构表达和优化智能体协作已有明确研究基础。对GUI任务而言，进一步值得考察的是执行状态怎样参与图的运行：例如，是否获得了新的动作反馈、当前路线是否停滞，以及完成核验是否仍缺少证据，都可能影响下一次应调用的推理角色及其输入。',
'本文采用可执行角色图组织语义理解、规划、监测、经验处理和动作求解，将节点连接与基于执行状态的激活条件共同纳入工作流表示。图在题内根据当前状态选择执行路径，每个任务绑定确定的图版本；已完成训练轨迹则为题后工作流修订提供依据。与以自由代码生成候选的ADAS及AFlow相比，本文将编辑范围集中于既有角色、信息连接和可解释的触发条件，便于将候选差异定位到具体的反馈处理过程。本文实验中的ADAS和AFlow为共同GUI接口下的适配版本，其方法边界和实现差异应在实验设置中明确说明。',
'候选工作流的接入还需要保证角色之间的信息衔接和执行协议成立。本文从真实训练轨迹中恢复决策前的输入，在相同截图、近期交互与内部状态下分别调用父图和候选图，将局部试用推进到下一步输出并检查协议可执行性。这一检查服务于候选的运行验证，后续完整任务用于评估成功率、恢复效果和调用成本。由此，本文将执行过程中的反馈利用与任务之间的工作流更新连接起来，并分别考察局部决策机制和冻结工作流的整题表现。'])]
for title,paras in sections:
 doc.add_heading(title,level=1)
 for text in paras:doc.add_paragraph(text)

doc.add_heading('参考文献',level=1)
refs=[
('[1] Gonzalez-Pumariega G, Tu V, Lee C L, et al. Scaling Agents for Computer Use.','https://arxiv.org/abs/2510.02250'),
('[2] Koh J Y, McAleer S, Fried D, Salakhutdinov R. Tree Search for Language Model Agents.','https://arxiv.org/abs/2407.01476'),
('[3] VLAA-GUI. Knowing When to Stop, Recover, and Search, A Modular Framework for GUI Automation.','https://arxiv.org/abs/2604.21375'),
('[4] Shinn N, Cassano F, Gopinath A, et al. Reflexion: Language Agents with Verbal Reinforcement Learning.','https://arxiv.org/abs/2303.11366'),
('[5] Agashe S, Han J, Gan S, et al. Agent S: An Open Agentic Framework that Uses Computers Like a Human.','https://arxiv.org/abs/2410.08164'),
('[6] Wang Z Z, Mao J, Fried D, Neubig G. Agent Workflow Memory.','https://arxiv.org/abs/2409.07429'),
('[7] Zhang W, Zhang X, Yu H, et al. ExpSeek: Self-Triggered Experience Seeking for Web Agents.','https://aclanthology.org/2026.findings-acl.1462/'),
('[8] Hu S, Lu C, Clune J. Automated Design of Agentic Systems.','https://arxiv.org/abs/2408.08435'),
('[9] Zhang J, Xiang J, Yu Z, et al. AFlow: Automating Agentic Workflow Generation.','https://arxiv.org/abs/2410.10762'),
('[10] Zhuge M, Wang W, Kirsch L, et al. Language Agents as Optimizable Graphs.','https://arxiv.org/abs/2402.16823')]
for text,url in refs:
 p=doc.add_paragraph();p.paragraph_format.first_line_indent=Pt(0);p.paragraph_format.keep_together=True;p.paragraph_format.space_after=Pt(6);p.paragraph_format.line_spacing=1.1
 run=p.add_run(text+' ');run.font.size=Pt(10)
 link=OxmlElement('w:hyperlink');link.set(qn('r:id'),p.part.relate_to(url,'http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink',is_external=True));rr=OxmlElement('w:r');pr=OxmlElement('w:rPr');c=OxmlElement('w:color');c.set(qn('w:val'),'000000');pr.append(c);rr.append(pr);tt=OxmlElement('w:t');tt.text='原文链接';rr.append(tt);link.append(rr);p._p.append(link)
for root in [doc.styles.element,doc.element]:
 for border in list(root.iter(qn('w:pBdr'))):border.getparent().remove(border)
footer=sec.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');footer._p.append(field)
doc.core_properties.title='相关工作中文稿';doc.core_properties.subject='测试时搜索与失败恢复 题内经验与跨任务记忆 工作流优化与自进化'
out=OUT/'相关工作_中文稿.docx';doc.save(out)
alltext='\n'.join(p.text for p in doc.paragraphs)
assert not any(x in alltext for x in ['不是','而是','并非'])
assert len(doc.sections)==1 and all(f'[{i}]' in alltext for i in range(1,11))
print(out);print('Chinese prose characters',sum(len(t) for _,ps in sections for t in ps))
