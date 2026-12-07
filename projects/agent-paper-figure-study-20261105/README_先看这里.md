# 多智能体 Agent / 自进化 Agent 顶会论文科研绘图学习包

整理日期：2026-11-05

这份资料包收录 23 篇 ICLR、ICML、NeurIPS、ACL 主会论文，分成“多智能体协作与编排”和“反思、自改进与自动 Agent 设计”两组。其中 12–23 为本次新增的 2025–2026 年论文。筛选时优先考虑三个条件：工作与主题直接相关；正式进入公认顶会主会；论文里有值得拆解的框架图、流程图或实验图表。未把 workshop、单纯 arXiv 预印本和只靠宣传页传播的项目混入主清单。

文件夹内容：

- `01_论文PDF`：23 篇正式论文 PDF。
- `02_重点图页`：从 PDF 实际渲染的 31 张高清页面，文件名注明论文、页码与图的用途。
- `03_总览联系表`：两组论文前 3 页的 6 张缩略总览，适合快速比较版式。
- `论文清单.csv`：可排序、筛选的论文索引。
- `references.bib`：可直接用于 LaTeX 的 BibTeX 条目。
- `下载校验.json`：每篇 PDF 的文件大小和 SHA-256，便于检查文件完整性。

## 一、论文清单与看图重点

| 编号 | 论文 | 顶会 | 主题 | 建议先看的图页 | 最值得学的表达 |
|---|---|---|---|---|---|
| 01 | MetaGPT | ICLR 2024 | 角色化多智能体软件开发 | `01_MetaGPT_p2_框架图.png` | 把角色、阶段、交付物、人类交互放进一张从左到右的故事图 |
| 02 | AgentVerse | ICLR 2024 | 通用多智能体协作 | `02_AgentVerse_p2_四阶段协作框架.png` | 用四阶段循环概括招募、决策、执行、评估，同时展示多轮迭代 |
| 03 | ChatDev | ACL 2024 | 对话驱动的软件开发团队 | p1 场景总览、p3 聊天链流程 | 一张图负责直觉和场景，一张图负责严格流程，信息分工清楚 |
| 04 | GPTSwarm | ICML 2024 | 可优化的 Agent 图结构 | `04_GPTSwarm_p2_可优化图表示.png` | 先定义节点、Agent、Swarm 三层抽象，再把通信与优化映射到边和节点 |
| 05 | Should we be going MAD? | ICML 2024 | 多智能体辩论策略评估 | `05_MultiAgentDebate_p3_策略对比图表.png` | 表格说明设计维度，散点和箱线图回答性能、成本与稳定性问题 |
| 06 | Reflexion | NeurIPS 2023 | 语言反馈与情景记忆 | `06_Reflexion_p2_反思任务总览.png` | 用并列任务轨迹展示同一个核心机制如何跨决策、编程、推理复用 |
| 07 | Self-Refine | NeurIPS 2023 | 自反馈迭代改写 | p2 反馈循环、p3 实例与算法 | 极简闭环图传达主思想，再用真实输入—反馈—改写样例落地 |
| 08 | RISE | NeurIPS 2024 | 训练模型进行递归自省 | `08_RISE_p2_训练推理流程.png` | 把训练与推理划成两个视觉区域，强调多轮状态、监督和最终聚合 |
| 09 | ADAS | ICLR 2025 | 自动设计 Agent 系统 | p2 Meta Agent Search、p3 ADAS 三组件 | 用“搜索空间—搜索算法—评估函数”建立领域框架，再用档案循环解释算法 |
| 10 | AgentSquare | ICLR 2025 | 模块化 Agent 搜索 | p2 总体框架、p3 模块设计空间 | 总览图讲搜索流程，第二张图专门定义模块空间与统一接口 |
| 11 | Gödel Agent | ACL 2025 | 自指与递归自修改 | p1 自指架构、p2 自由度对比 | 一张模块边界图解释自修改，另一张渐进对比图建立设计自由度层级 |
| 12 | EvoMAC | ICLR 2025 | 自进化多智能体协作网络 | p4 文本反向传播、p5 软件开发实例 | 把抽象演化范式与具体软件团队更新拆成两张图，形成理论—实例对应 |
| 13 | AFlow | ICLR 2025 | 自动工作流生成 | `13_AFlow_p5_MCTS工作流搜索.png` | 三栏并排展示搜索空间、搜索过程和搜索结果，边界清楚 |
| 14 | WebRL | ICLR 2025 | 自进化在线课程学习 | `14_WebRL_p2_自进化课程学习.png` | 把任务生成、过滤、经验回放、策略更新与能力曲线放进一个闭环 |
| 15 | Multiagent Finetuning | ICLR 2025 | 多智能体数据生成与自改进 | `15_MultiagentFinetuning_p3_多智能体微调闭环.png` | 用左右两个虚线区分数据生成社会与待训练模型，突出跨轮迭代 |
| 16 | AgentPrune | ICLR 2025 | 多智能体通信拓扑剪枝 | `16_AgentPrune_p1_通信剪枝总览.png` | 用问题图—消息图—剪枝结果讲清空间与时间冗余 |
| 17 | Evolving Orchestration | NeurIPS 2025 | 强化学习动态编排 | `17_EvolvingOrchestration_p1_木偶师动态编排.png` | 用“木偶师—木偶”视觉隐喻解释中央策略怎样动态选择 Agent |
| 18 | AgentNet | NeurIPS 2025 | 去中心化进化协调 | p2 范式对比、p3 系统演化流程 | 先对比中央控制与去中心化，再按初始化—设计—执行—演化讲系统 |
| 19 | MetaFlowLLM | NeurIPS 2025 | 层级经验复用 | `19_MetaFlowLLM_p2_经验复用范式.png` | 横向对比四种经验范式，突出层级经验树相对轨迹与指南的结构优势 |
| 20 | EvoMAS | ICML 2026 | 多智能体配置进化生成 | `20_EvoMAS_p3_配置空间进化流程.png` | 把时间轴、候选池、记忆、执行与选择/变异/交叉放进一张高密度总览 |
| 21 | EvolveR | ICML 2026 | 经验原则蒸馏与策略演化 | `21_EvolveR_p2_经验原则蒸馏闭环.png` | 用四象限呈现从无状态执行到外部反馈驱动原则蒸馏的逐级演化 |
| 22 | Mem2Evolve | ACL 2026 | 能力扩展与经验蒸馏协同演化 | p1 协同演化、p2 双记忆框架 | 三行范式对比先解释研究缺口，再用资产记忆与经验记忆展开实现 |
| 23 | Evolving Agents | ACL 2026 | 准符号抽象驱动的 Agent 演化 | `23_EvolvingAgents_p2_EvA总体架构.png` | 上层画共享抽象，下层画 Perceptor/Actor/Controller 与反馈循环 |

### 2025–2026 年论文的绘图变化

近期论文更强调“系统中的哪一部分会被更新”。EvoMAC 明确画出 Agent 增删、提示修改与网络更新；AFlow 和 EvoMAS 把工作流或多智能体配置视为搜索对象；MetaFlowLLM、EvolveR、Mem2Evolve 进一步区分原始轨迹、抽象原则、经验树、资产记忆与经验记忆。画自进化系统时，建议把候选对象、反馈来源、更新算子、长期存储和跨任务复用分别标出，避免用一个笼统的循环箭头代替机制。

2026 年图的密度整体更高。EvoMAS 把多代搜索、候选池和长期经验放在同一张总览，Mem2Evolve 用上下对比解释单线演化的局限与协同演化的优势。高密度图仍然保留清晰的视觉层级：主流程使用粗箭头或大边框，算子放在局部虚线区，长期状态放在两侧，解释性文字靠近对应模块。

## 二、推荐阅读顺序

如果当前只看 2025–2026 年，建议从 AFlow、EvoMAC、EvolveR、Mem2Evolve、EvoMAS 依次阅读。AFlow 的三栏结构最容易复刻；EvoMAC 展示文本反馈怎样作用到多智能体网络；EvolveR 和 Mem2Evolve 展示经验如何从轨迹变成可复用知识；EvoMAS 最适合学习高密度、跨任务进化总览图。多智能体编排方向可以再看 AgentNet 和 Evolving Orchestration，对比去中心化拓扑演化与中央策略动态选 Agent 的两种表达。

如果目的是快速学习“论文框架图怎么画”，建议从 Self-Refine 开始。它的 Figure 1 元素极少，输入、模型、反馈、改写和循环箭头已经构成完整论证，最容易看清每个图形元素承担的功能。随后看 Reflexion 和 RISE，对比同类自改进概念怎样从极简闭环扩展为多任务机制图、训练—推理流程图。

第二阶段看 MetaGPT、ChatDev 和 AgentVerse。三篇都在讲多角色协作，却采用不同叙事层级。MetaGPT 把 SOP、角色和中间产物串成线性流程；ChatDev 用场景插画建立直觉，再用聊天链补足严格流程；AgentVerse 把系统压缩为四阶段循环。对自己的工作画图时，可以据此判断核心贡献更适合“流水线”“分阶段闭环”还是“角色交互场景”。

第三阶段看 GPTSwarm、ADAS、AgentSquare 和 Gödel Agent。这组更接近 Agent 系统结构搜索与自进化。GPTSwarm 先建立图抽象，ADAS 展示开放式搜索循环，AgentSquare 展示模块化搜索空间，Gödel Agent 展示自修改边界与自由度层级。它们适合学习如何把抽象的“可优化对象”画得具体。

最后看 Multi-Agent Debate。它的价值主要在实验表达：作者把策略差异先编码成表格，再用散点图和箱线图比较准确率、调用成本和表现分布。方法图负责说明系统如何工作，结果图负责回答方法是否有效，两类图不要混成一张。

## 三、这些顶会图的共同规律

第一，核心图通常在第 1～2 页出现，并承担“读者只看这一张图也能复述论文主张”的任务。好图会明确给出输入、关键变换、反馈来源、可更新对象和输出。颜色、头像和图标负责分组与识别，箭头和边界负责表达因果、时序与所有权。

第二，一张图只保留一条主叙事。MetaGPT 的主线是软件交付流程，GPTSwarm 的主线是从节点到复合图，ADAS 的主线是生成—评测—归档—继续搜索。局部细节通过小面板或第二张图展开，避免在总览图里塞满提示词、公式和实验数字。

第三，颜色数量通常有限，并有稳定语义。Self-Refine 用不同浅色区分输入、模型、反馈和改写；AgentSquare 用颜色区分规划、推理、工具与记忆；Gödel Agent 用虚线边界强调 Agent 内外。建议固定 3～5 个主色，保证同一颜色在全图只表达一种概念，同时保留形状、边框或文字标签，让灰度打印仍可理解。

第四，图里会同时使用“抽象符号”和“具体实例”。GPTSwarm 用三角形、圆形、方形表示通用节点，同时放入搜索、API、Python 等图标帮助读者建立直觉。ADAS 在搜索循环下方给出三个已发现 Agent 的缩略结构。抽象层表达可泛化机制，实例层证明这个机制确实能落到系统结构上。

第五，闭环箭头必须标明反馈是什么、更新什么。仅画一个环形箭头会留下大量歧义。Reflexion 标出反馈进入反思与记忆，Self-Refine 明确反馈和改写两步，ADAS 明确任务评测后进入档案，Gödel Agent 明确 sensor、executor、logic 与自身代码的关系。

第六，图注承担第二层解释。优质图注会说明图的范围、编号步骤和非显然语义，正文负责进一步论证。制作自己的图时，可以先写一句完整图注，再检查图中是否已经覆盖图注里的关键名词和关系。

## 四、可以直接复用的绘图结构

画多智能体工作流时，可采用“输入/需求 → 角色或专家招募 → 协作/决策 → 执行 → 验证 → 产物”的水平主线。角色放在泳道或分组框中，中间产物贴在对应箭头旁，反馈用一条颜色较浅的回边表示。主流程保持粗实线，数据或经验传递使用细线或虚线。

画自进化系统时，可采用双层结构。内层展示当前 Agent 的执行过程，外层展示任务结果如何形成反馈、经验或候选更新。图上要清楚区分本任务内迭代、跨任务积累、参数更新、提示词更新、工作流更新与代码更新，避免统称为“evolution”。如果存在门控或发布条件，把评测器放在候选进入长期记忆或正式系统之前。

画自动搜索框架时，可采用“搜索空间—搜索器—评估器—档案”四块结构。搜索空间说明哪些部件可以变化；搜索器说明选择、变异、重组或编程过程；评估器说明任务与指标；档案说明如何保留历史候选并影响下一轮。ADAS 和 AgentSquare 是这类图的直接参考。

## 五、实际动手时的检查清单

开始画图前，先用一句话写出读者看完图应得到的结论。随后列出必要模块和有方向的关系，再选择线性流程、闭环、分层架构或图结构。完成草图后缩放到论文单栏或双栏的实际宽度检查；所有文字、箭头和图例都应清晰可读。导出时优先保留 SVG 或 PDF 矢量源文件，并附一张 PNG 供快速预览。

复核时重点检查：箭头方向是否准确；虚线、实线和颜色是否有定义；同一模块是否在不同位置换了名称；反馈回到哪个对象；图注是否能独立说明范围；灰度显示是否仍能区分关键元素；图中有没有无法从论文方法或实验中找到依据的装饰性模块。

## 六、官方论文页面

1. MetaGPT — <https://proceedings.iclr.cc/paper_files/paper/2024/hash/6507b115562bb0a305f1958ccc87355a-Abstract-Conference.html>
2. AgentVerse — <https://proceedings.iclr.cc/paper_files/paper/2024/hash/578e65cdee35d00c708d4c64bce32971-Abstract-Conference.html>
3. ChatDev — <https://aclanthology.org/2024.acl-long.810/>
4. GPTSwarm — <https://proceedings.mlr.press/v235/zhuge24a.html>
5. Should we be going MAD? — <https://proceedings.mlr.press/v235/smit24a.html>
6. Reflexion — <https://proceedings.neurips.cc/paper_files/paper/2023/hash/1b44b878bb782e6954cd888628510e90-Abstract-Conference.html>
7. Self-Refine — <https://proceedings.neurips.cc/paper_files/paper/2023/hash/91edff07232fb1b55a505a9e9f6c0ff3-Abstract-Conference.html>
8. RISE — <https://proceedings.neurips.cc/paper_files/paper/2024/hash/639d992f819c2b40387d4d5170b8ffd7-Abstract-Conference.html>
9. ADAS — <https://proceedings.iclr.cc/paper_files/paper/2025/hash/36b7acf6f6010652b3f2a433774a66fe-Abstract-Conference.html>
10. AgentSquare — <https://proceedings.iclr.cc/paper_files/paper/2025/hash/0ae94013da7cd459402fd77874e09ee3-Abstract-Conference.html>
11. Gödel Agent — <https://aclanthology.org/2025.acl-long.1354/>
12. EvoMAC — <https://proceedings.iclr.cc/paper_files/paper/2025/hash/39af4f2f9399122a14ccf95e2d2e7122-Abstract-Conference.html>
13. AFlow — <https://proceedings.iclr.cc/paper_files/paper/2025/hash/5492ecbce4439401798dcd2c90be94cd-Abstract-Conference.html>
14. WebRL — <https://proceedings.iclr.cc/paper_files/paper/2025/hash/c66e1fcc9691aae706250638f36f681b-Abstract-Conference.html>
15. Multiagent Finetuning — <https://proceedings.iclr.cc/paper_files/paper/2025/hash/1d50221b03ced7152d8750c9d1e66cba-Abstract-Conference.html>
16. AgentPrune — <https://proceedings.iclr.cc/paper_files/paper/2025/hash/bbc461518c59a2a8d64e70e2c38c4a0e-Abstract-Conference.html>
17. Multi-Agent Collaboration via Evolving Orchestration — <https://proceedings.neurips.cc/paper_files/paper/2025/hash/f1320d2e2842169c6fc89dcbd80e94d0-Abstract-Conference.html>
18. AgentNet — <https://proceedings.neurips.cc/paper_files/paper/2025/hash/9a379c1b05793d1c42dc832269834515-Abstract-Conference.html>
19. MetaFlowLLM — <https://proceedings.neurips.cc/paper_files/paper/2025/hash/5c882988ce5fac487974ee4f415b96a9-Abstract-Conference.html>
20. EvoMAS — <https://proceedings.mlr.press/v306/hu26bg.html>
21. EvolveR — <https://proceedings.mlr.press/v306/wu26bf.html>
22. Mem2Evolve — <https://aclanthology.org/2026.acl-long.952/>
23. Evolving Agents — <https://aclanthology.org/2026.acl-long.754/>

这份包主要服务于科研绘图学习。复用任何原图时应按论文和出版社要求标注来源；为自己的论文画新图时，建议借鉴信息结构、视觉层级和叙事方式，重新设计具体构图与视觉元素。
