SAGE_v6 — 可进化的角色局部流程

这是独立的Python包sage6，版本6.0.0。公共入口为Workflow、Settings、run与
experiment.run_case。v4/v5包、学习检查点和结果均不由本项目加载或改写。
基础GUI/模型传输模块从已审计v5做独立快照，来源哈希见SOURCE-LINEAGE.json；
运行时没有sage3/sage5导入。实验宿主仅共享原生OSWorld环境与计费基础设施。

进化范围
1. 全局五角色条件流程保留；增加每个角色独立的局部流程。
2. 局部节点reason、select_evidence、revise_goals、invoke由固定解释器执行，
   可进化顺序、条件、失败分支和有界循环。revise_goals仅Planner可用。
3. 原始义务作为不可修改的根节点。局部目标可拆分、合并同父叶节点、修改依赖。
   所有修改以事务提交，循环依赖/非法目标导致整体回滚；受影响的完成状态和证据失效。
4. 证据选择读取真实存档截图，再交给后续步骤。Critic只能引用实际展示的帧。
   由原题独立生成核验标准的步骤固定，不受Planner或局部诊断污染。
5. 可进化停滞阈值、角色策略和上下文选择。当前不生成任意Python代码、不增加第六角色，
   不修改官方评分、不改变工具权限；这些是本版明确的边界。

接口管理
workflow.py负责schema version2，拒绝隐式读取v5的version1。
procedures.py负责局部节点权限、边、终止性检查和局部输出协议。
memory.py负责原始义务、子目标依赖及证据生命周期。
runtime.py统一接入局部解释器；session.py是所有项目模型请求和维护计费的唯一入口。
client.py根据显式_local_operation选择局部输出协议，正式invoke仍沿角色原输出协议。
experiment.py继续负责真实环境准备、官方评分和finally清理。
动作解释器、评分器、每题限额均不能被学习提案替换。

学习实验
与v4/v5使用同一93道训练题（含已授权的两道网盘替换）、36道验证题池和66道历史测试题。
3轮，每轮31道训练题，18道父子候选配对验证题，完成93道有效训练才进入冻结测试。
工作流初始局部程序均为单invoke；局部诊断/检索/拆分由学习产生候选并经配对验证选择。
从这个初始状态启动的训练轨迹暂不代表已经学到局部程序，须检查proposal/review与激活事件。
GLM-5.3-Flash/low；任务顺序种子2302、原生环境种子0，明确分开。
v6最多4题并发，和已有实验共享15个API请求位及学校原生资源门控。
沿用户指令取消本批累计预算上限，保留每题150次项目调用、50动作和7200秒限制。
局部程序的所有调用计入项目成本；维护层费用继续独立，旧未知费用不自动重放。
历史66道测试题已用于人工诊断，结果是历史回归比较，不能称全新未见泛化。

本地验证：PYTHONPATH=src python -m unittest discover -s tests -v
候选导出：python -m sage6 --export-default candidate.json
候选校验：python -m sage6 --validate candidate.json
实验部署和启动回执见runs/learning93-20261125；运行时用服务器status.json和逐题events核验。
