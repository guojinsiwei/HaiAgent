import sys,json,re
from pathlib import Path
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Pt,RGBColor
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path(__file__).resolve().parent
SOURCE=Path('C:/Users/54177/Desktop/15篇论文Contribution中文整理_标题加粗.docx')
DEST=ROOT/'30篇论文Contribution中文整理_CVPR增补版.docx'
BASE='https://openaccess.thecvf.com/content/'
PAPERS=[
('CogAgent：面向 GUI 理解与操作的视觉语言模型',2024,'Hong_CogAgent_A_Visual_Language_Model_for_GUI_Agents',[
'提出面向 GUI 理解与导航的视觉语言模型 CogAgent，以截图作为视觉输入，支持对界面内容的理解和操作决策，并兼顾通用视觉问答能力。',
'设计轻量高分辨率交叉模块。将高分辨率图像分支通过交叉注意力接入原有低分辨率视觉语言模型，在识别微小元素和文字的同时控制计算与显存开销。',
'在 Mind2Web、AITW 及多项视觉问答基准上验证效果，考察模型在电脑与移动端导航、文字密集图像理解和通用视觉任务中的表现。']),
('ShowUI：面向 GUI 视觉智能体的视觉语言动作模型',2025,'Lin_ShowUI_One_Vision-Language-Action_Model_for_GUI_Visual_Agent',[
'提出界面引导的视觉 token 选择机制。将截图组织为反映界面连接关系的图，识别冗余视觉信息，在自注意力计算中有选择地保留视觉 token。',
'设计交错式视觉语言动作流。统一组织截图、指令与动作，支持导航历史管理及单张截图对应的多轮交互训练，提高训练与执行中的信息利用效率。',
'在截图定位和网页、移动端及在线导航任务上验证效果，评估轻量模型的任务能力，并分析视觉 token 削减对训练效率和运行速度的影响。']),
('iSHIFT：具备自适应感知的轻量快慢速 GUI 智能体',2026,'Mehrotra_iSHIFT_Lightweight_Slow-Fast_GUI_Agent_with_Adaptive_Perception',[
'提出结合隐式思维与感知控制的快慢速 GUI 推理框架，使轻量模型能够依据任务需求，在依赖全局线索的快速处理与精细定位之间调整计算方式。',
'设计感知 token 及相应训练策略。对需要高精度感知的任务有条件地加入感知标记，引导模型关注相关屏幕区域，并学习任务复杂性与感知需求之间的联系。',
'在多项基准上验证任务表现与计算效率，比较轻量模型和更大模型的效果，分析自适应推理与视觉感知设计带来的性能和计算开销权衡。']),
('CES：基于执行反馈强化学习的长程 GUI 调度',2026,'Deng_Training_High-Level_Schedulers_with_Execution-Feedback_Reinforcement_Learning_for_Long-Horizon_GUI',[
'提出协调器、执行器与状态跟踪器协同的长程 GUI 框架。由协调器负责任务规划与分解，状态跟踪器压缩和维护上下文，执行器完成具体操作。',
'提出分阶段的执行反馈强化学习算法，训练高层协调与状态管理能力，使调度模块能够依据实际执行反馈改进，并与不同低层执行器组合使用。',
'在长程任务基准和不同执行器设置下开展实验，验证高层调度与状态跟踪对任务表现的改善，并分析所训练模块的迁移与即插即用能力。']),
('离散扩散视觉语言模型在 GUI 定位中的应用',2026,'Kumbhar_Towards_GUI_Agents_Vision-Language_Diffusion_Models_for_GUI_Grounding',[
'将离散扩散视觉语言模型适配为 GUI 定位模型，以多模态输入到文本生成的形式预测单轮动作与目标框，探索自回归模型之外的 GUI 操作建模方式。',
'提出结合线性掩码与确定性掩码的混合调度策略，使训练过程更好地利用目标框几何结构，改善定位预测的准确性。',
'在覆盖网页、桌面与移动界面的四个数据集上验证效果，并系统分析扩散步数、生成长度、分块长度与训练域多样性对准确率和延迟的影响。']),
('HATS：面向 GUI 智能体的难度感知轨迹合成',2026,'Shao_HATS_Hardness-Aware_Trajectory_Synthesis_for_GUI_Agents',[
'提出以动作语义歧义衡量难度的探索机制，引导交互采集关注语境依赖、序列依赖或视觉含义不明确的动作，提高挑战性轨迹的覆盖。',
'提出对齐引导的轨迹精炼机制，迭代检查和修复指令与执行的一致性，并将精炼反馈用于更新难度信号，与探索过程形成闭环。',
'通过 GUI 基准实验验证轨迹合成方法的效果，比较训练后智能体的任务表现，考察难度驱动探索与一致性精炼对泛化能力的作用。']),
('Dual-VCR：通过双视图上下文增强网页导航',2024,'Kil_Dual-View_Visual_Contextualization_for_Web_Navigation',[
'提出 HTML 元素的双视图表示方法，将文本元素与截图中的边界框及视觉内容对应，为网页动作选择提供更完整的元素信息。',
'设计基于视觉邻域的上下文建模方法，结合邻近元素的文本、视觉和位置信息增强当前元素表示，补充 HTML 或 DOM 邻接关系难以提供的任务语境。',
'在 Mind2Web 的跨任务、跨网站和跨领域设置中开展实验，验证双视图上下文表示对元素选择及网页导航表现的改善。']),
('CoTS：通过协作树搜索增强具身多智能体协同',2025,'Zu_Collaborative_Tree_Search_for_Enhancing_Embodied_Multi-Agent_Collaboration',[
'提出协作树搜索框架，在改进的蒙特卡洛树中组织多智能体对长期协作计划的讨论，并以语言模型评价的奖励引导候选协作方案搜索。',
'设计计划评估模块，结合执行进展判断现有计划是否仍然适用，使系统能够在必要时更新计划，同时减少过于频繁的计划变化造成的动作混乱。',
'在 CWAH 和 TDW-MAT 具身协作环境中开展比较与分析实验，考察任务完成、协作分工、通信和规划开销等方面的表现。']),
('Optimus-2：目标观察动作联合条件化的 Minecraft 智能体',2025,'Li_Optimus-2_Multimodal_Minecraft_Agent_with_Goal-Observation-Action_Conditioned_Policy',[
'提出结合多模态高层规划与目标观察动作条件化策略的智能体，通过语言目标引导低层动作预测，支持多种开放世界任务。',
'设计动作引导的行为编码器，建模各时刻观察与动作之间的关系，并与历史交互序列结合，将行为信息压缩为定长 token 供策略模型使用。',
'在 Minecraft 的原子任务、长程任务和开放式指令任务上验证效果，分析历史行为建模与目标条件化控制对任务完成表现的作用。']),
('RoboAgent：通过基础能力链实现具身任务规划',2026,'Xu_RoboAgent_Chaining_Basic_Capabilities_for_Embodied_Task_Planning',[
'提出由能力驱动的规划流程。调度器按需调用具有独立上下文的基础视觉语言能力，将复杂的多轮规划转化为可组织、可追踪的能力调用链。',
'设计结合专家计划行为克隆、模型轨迹 DAgger 训练与专家策略引导强化学习的多阶段训练方法，利用环境信息为基础能力提供监督。',
'在具身任务规划基准上验证效果，考察能力调度、多阶段训练及数据增强对长程交互、推理和任务完成表现的作用。']),
('IEVE：实例感知的探索验证与利用导航框架',2024,'Lei_Instance-aware_Exploration-Verification-Exploitation_for_Instance_ImageGoal_Navigation',[
'提出实例感知的探索、验证与利用导航框架，将目标实例确认组织为序贯决策过程，使智能体能够在证据不足时主动靠近并继续观察候选对象。',
'设计结合当前观察、目标图像和智能体至候选对象距离的匹配函数，区分已确认目标与潜在目标，为验证行为和导航目标选择提供依据。',
'在 HM3D-SEM 上验证实例目标导航效果，并结合不同分割模型进行比较，考察方法对相似干扰对象和观察视角变化的处理能力。']),
('V*：以引导式视觉搜索增强多模态推理',2024,'Wu_V_Guided_Visual_Search_as_a_Core_Mechanism_in_Multimodal',[
'提出语言模型引导的视觉搜索机制 V*，利用世界知识和场景线索在高分辨率图像中寻找与问题有关的目标，支持细粒度视觉定位。',
'设计结合搜索与问答的 SEAL 架构，使用视觉工作记忆组织全局图像和搜索所得的目标区域，将相关视觉证据重新提供给模型开展推理。',
'通过高分辨率视觉细节问答等实验验证效果，分析视觉搜索对目标定位和答案准确性的作用，并比较不同搜索与视觉输入设置。']),
('OPERA：通过过度信任惩罚与回溯缓解多模态幻觉',2024,'Huang_OPERA_Alleviating_Hallucination_in_Multi-Modal_Large_Language_Models_via_Over-Trust',[
'提出解码阶段的过度信任惩罚，根据模型注意力中的知识聚集现象调整候选 token 分数，抑制生成过程对少数摘要 token 的过度依赖。',
'设计回溯与重新分配策略，检查已经生成序列中的摘要 token，在必要时回退并重新选择生成路径，缓解错误内容在后续生成中的累积。',
'在不同多模态模型与多项幻觉评价设置中验证效果，考察无需额外训练的解码干预对幻觉缓解、生成质量与泛化能力的影响。']),
('VASparse：基于视觉感知稀疏化的高效幻觉缓解',2025,'Zhuang_VASparse_Towards_Efficient_Visual_Hallucination_Mitigation_via_Visual-Aware_Token_Sparsification',[
'提出视觉感知的 token 稀疏化方法，在解码阶段减少冗余 token，同时保留与图像有关的上下文，以兼顾视觉信息利用和推理效率。',
'设计基于稀疏化的视觉对比解码与注意力重校准方法，调整可能引发幻觉的输出分布，并惩罚对文本 token 的注意力聚集，减少重复解码开销。',
'在四个基准和不同视觉语言模型上验证幻觉缓解效果，比较输出可靠性与解码速度，分析各项无需额外训练的干预机制。']),
('Critic-V：通过独立视觉评论模型改进多模态推理',2025,'Zhang_Critic-V_VLM_Critics_Help_Catch_VLM_Errors_in_Multimodal_Reasoning',[
'提出解耦推理与评论的双模型框架，由推理模型生成解答，独立评论模型提供自然语言反馈，迭代改进视觉理解和推理路径。',
'提出评论模型的偏好优化方法，以规则奖励对评论质量排序，构建偏好对并采用直接偏好优化训练，提升反馈的有效性与针对性。',
'在八个多模态推理基准上验证准确性与效率，比较不同推理和评论组合，分析偏好优化后的评论反馈对推理可靠性的改善。']),
]

def link(p,text,url):
 h=OxmlElement('w:hyperlink');h.set(qn('r:id'),p.part.relate_to(url,RT.HYPERLINK,is_external=True))
 r=OxmlElement('w:r');pr=OxmlElement('w:rPr');f=OxmlElement('w:rFonts')
 for k in ['ascii','hAnsi','eastAsia','cs']:f.set(qn('w:'+k),'微软雅黑')
 pr.append(f)
 for name,attrs in [('b',{}),('bCs',{}),('color',{'val':'000000'}),('sz',{'val':'22'}),('szCs',{'val':'22'})]:
  e=OxmlElement('w:'+name)
  for k,v in attrs.items():e.set(qn('w:'+k),v)
  pr.append(e)
 r.append(pr);t=OxmlElement('w:t');t.text=text;r.append(t);h.append(r);p._p.append(h)

doc=Document(SOURCE)
assert sum(p.text=='Contribution' for p in doc.paragraphs[:75])==15
old_xml=[p._p.xml for p in doc.paragraphs[:75]]
for p in list(doc.paragraphs[75:]):p._element.getparent().remove(p._element)
records=[]
for title,year,slug,items in PAPERS:
 url=f'{BASE}CVPR{year}/html/{slug}_CVPR_{year}_paper.html'
 p=doc.add_paragraph();p.paragraph_format.keep_with_next=True;p.paragraph_format.keep_together=True;p.paragraph_format.space_before=Pt(12)
 link(p,f'{title}（CVPR {year}）',url)
 p=doc.add_paragraph('Contribution');p.paragraph_format.keep_with_next=True
 for j,t in enumerate(items):
  p=doc.add_paragraph(f'{j+1}. {t}');p.paragraph_format.keep_together=True;p.paragraph_format.keep_with_next=j<2
  for r in p.runs:
   r.font.name='微软雅黑';r.font.size=Pt(11);r.font.color.rgb=RGBColor(0,0,0)
   r._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'),'微软雅黑')
 records.append({'title':title,'venue':f'CVPR {year} main conference','source':url,'contributions':items})
doc.core_properties.title='30篇论文Contribution中文整理 CVPR增补版'
doc.core_properties.comments='新增15篇均依据CVF官方CVPR主会论文集核验；会议年份在标题注明。贡献为依据正式发表版本方法和实验归纳的中文三条，原文条目数可能不同。原有15篇保持不变。'
doc.save(DEST)
q=Document(DEST)
assert [p._p.xml for p in q.paragraphs[:75]]==old_xml
assert len(PAPERS)==15 and len(q.paragraphs)==150
assert sum(p.text=='Contribution' for p in q.paragraphs)==30
assert all('/CVPR202' in x['source'] and '/html/' in x['source'] and 'CVPR2025W' not in x['source'] and '2026F' not in x['source'] for x in records)
(ROOT/'cvpr15_sources_20261101.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
print(DEST)
print('Verified: original 15 entries preserved; new 15 replaced with CVPR main-conference papers; 30 papers total.')
