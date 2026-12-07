# YZ v05：跨任务学习 Agent 协作经验

本版围绕语义探索中的协作问题改进整个团队。任务结束后，模型结合已接受的角色输出、实际动作和执行反馈，提出带适用条件的协作经验。新任务按当前路线和界面检索经验，Planner、Solver、Monitor 分别接收对应指导，并通过明确的交接记录传递待核查事项和观察结果。

这是独立开发副本。v04、历史实验及正式运行目录保持原样。本版的候选内容由模型从轨迹中提炼；v04 的四种排序组合没有接入新的学习流程。角色、GUI 动作边界和 Critic 验收保持原有实现。

## 从一个任务到下一个任务

1. 新 Agent 启动时解析经验库当前发布版本，将完整内容与哈希固定到本任务。任务途中发布新版不会改变正在执行的任务。
2. 每次生成 Planner、Solver、Monitor 上下文，按当前路线和新鲜界面语义选择最多三条经验。当前没有路线与语义时使用任务描述。检索采用可审计的短语匹配，条件是否成立由角色结合当前证据判断。
3. Planner 和 Monitor 对实际收到的经验返回 `collaboration_review`，说明采用、重新核查或跳过，并给下一个角色留下具体交接。程序校验完整性和当前任务证据引用；旧观测、旧路线或已经被更新取代的交接需要重新核查。
4. Solver 保留原生动作协议。控制器将其收到的指导、实际派发的动作、后续真实观测和 Monitor 判断关联记录。日志中的 `solver_adoption: unmeasured` 明确表示没有从“看到经验”推断“采用经验”。
5. 明确结束任务后，开启学习的 Agent 使用已有计费客户端做一次逻辑反思调用。输出可以新增经验，也可以通过停用旧条目、生成新条目来收窄条件或合并经验。无可靠依据时允许不产生候选。
6. 候选保存为待评估版本。只有通过正常和失败局部片段的真实模型对照、独立任务级验证，才允许发布；后续新任务加载发布版本。可回退到曾经发布过的版本。

例如，轨迹显示团队重复操作，却始终没有确认前置条件。候选经验可以要求 Planner 明确前置条件，Solver 检查当前界面，Monitor 将“条件未满足”与“操作无效”区分后反馈。学到的内容及每个角色的指导来自反思模型，程序负责版本、来源、交接协议和验收约束。

## 经验与当前证据分开保存

运行记录包含 `condition`、`avoid_when`、`lesson`、三个角色的指导和检索短语。历史任务、轨迹哈希、事件索引及证据编号放在经验库来源记录中，不进入新任务的运行经验。新任务仍从空的任务记忆和证据档案开始。

经验正文禁止嵌入历史局部编号、可执行 GUI 代码和坐标。它被明确标记为历史建议，不能代替当前观察、原始任务或验收依据。正文内容哈希去重，运行经验池最多 64 条。传入单次角色请求的经验与交接合计限制为 6000 字符，按完整条目选择，保留条件和反例，不截断后冒充完整规则。

源轨迹、模型请求和原始返回独立保存并核对哈希。有效/无效的来源标签需要关联已接受的 Monitor 反馈和实际完成的动作证据。候选正文必须对应保存的原始模型返回。合成来源、测试模型或缺少分析工件的版本会被隔离，无法发布。来源真实性仍依赖可信运行器；哈希证明文件完整性。

## 启动与配置

在本目录使用 Node 22+，Python 使用原 YZ 依赖。正式运行需要本目录的 `yz_source`，并沿用已有明确模型、预算与平台配置。

```powershell
node cli.mjs init --registry registry
node cli.mjs prepare --registry registry --base-config BASE.json --out NEXT.json --mode shadow --learn yes
```

`NEXT.json` 指向经验库；每次新建 Agent 解析一次 active 版本，并在任务目录写出 `collaboration-config.json`。`shadow` 计算和记录检索结果，角色实际请求保持原生。`enforce` 才向角色提供已发布经验。初始 active 是空经验版本。

`--learn yes` 接通任务结束学习，消耗原有任务预算，遵守原请求数、时间和输出限制。一次逻辑调用可能触发现有客户端的有限传输恢复，全部计费记录保留。省略该参数时不发起学习调用。学习失败会留下状态和轨迹，不改变任务结果、不重新操作 GUI、不自动发布候选。

OSWorld 运行器和版本内 WebArena worker 在环境结束或步数耗尽时调用 `finish_task` 封存轨迹；其他适配器应在明确结束任务时调用 `agent.finish_task(reason)`，随后 `agent.close()`。尚未获得观察的末尾动作保持未核实，结束原因不能替代成功判定。官方评分不输入反思模型。运行器最终费用在结束学习后统计。

长轨迹按完整的事件、证据和角色交互记录选取片段，保留原始索引，明确记录省略范围。经验也按预算选取，优先当前任务实际涉及的条目。所有完整输入另存。发生发布版本变化时，旧任务学习材料保留；旧版本上的反思不自动叠加到新版本。

候选评估导出固定版本：

```powershell
node cli.mjs status --registry registry
node cli.mjs prepare --registry registry --base-config BASE.json --out CANDIDATE.json --version CANDIDATE_ID --evaluation yes --mode enforce
node cli.mjs evaluate --registry registry --report REPORT.json
node cli.mjs promote --registry registry --report-id REPORT_ID
node cli.mjs rollback --registry registry --version PREVIOUS_ID
```

候选评估配置关闭学习，保持验证任务与训练任务隔离。`evaluate` 检查独立工件，`promote` 再次检查后才启用。源码变化后必须使用新注册表重新验证。旧配置不会被覆盖。

CLI 也提供独立导入接口：

```powershell
node cli.mjs ingest --registry registry --snapshot RUN/controller.json --provenance production_snapshot
node cli.mjs propose --registry registry --proposal RUN/collaboration-learning/proposal.json
```

这些命令本身不调用模型。`propose` 接收真实反思原始返回及来源工件，不从固定枚举中挑选策略。

## 验证范围

普通测试覆盖经验来源、内容完整性、隔离、版本发布与回退、角色交接、状态恢复，以及真正的 Python→Node 运行接口。跨任务联通测试使用明确的模拟模型，证明任务 A 的候选能使任务 B 的不同角色收到对应指导，不能用于证明实际探索收益。

`audit-frozen.mjs` 对历史真实冻结输入检查关闭/影子模式等价、图像与验收输入不变、经验注入范围。其中经验为人工构造的测试内容，零模型调用，属于接入审计。

本轮扩展审查见 `artifacts/review-test/MECHANISM-REVIEW.txt`，测试结果见同目录 `RESULTS.json`。受控经验的真实模型局部对照与“实际学习产生经验后是否获得收益”分别报告；任务级收益仍待评估。局部对照在首次需要新 GUI 动作或观测时停止；不得用分叉后的旧截图续跑。评估报告格式沿用 `EVALUATION.txt`，其中 `policy_id` 对应本版运行经验内容哈希。训练任务及祖先训练任务不能作为验证集；正常片段误拦、失败片段错误放行、任务成功率和成本均进入门控。

```powershell
$env:TEMP=(Resolve-Path .test-tmp).Path
$env:TMP=$env:TEMP
node --test tests/*.test.mjs
node --test yz_source/tests/*.test.mjs
python -B tests/bridge_smoke.py
python -B -m unittest discover -s tests -p "test_collaboration_*.py"
node audit-frozen.mjs artifacts/frozen-audit
```

主要实现：`yz_source/src/collaboration-experience.mjs`、`yz_source/src/controller.mjs`、`yz_source/python/collaboration_config.py`、`yz_source/python/collaboration_learning.py`、`lib/experience-store.mjs` 和 `cli.mjs`。最终本地结果见 `artifacts/STATUS.json`。
