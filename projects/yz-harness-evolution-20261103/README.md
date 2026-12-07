# YZ Harness Evolution 0.1

这是独立的调度策略进化原型。五角色、模型配置、任务内记忆和验收规则沿用 `projects/YZ` 的本地 `0.6.0+delivery1` 源码快照；没有将它标成线上 0.6.1，也没有切换正式实验。

第一版贯通：真实轨迹诊断 → 有限规则空间生成候选 → shadow 注册 → 精确调度切片冻结与回放 → 配对验证证据检查 → 晋级/回退 → 导出供新任务使用的配置。记忆策略、信息传递策略的自动修改尚未实现。

## 可修改范围

唯一规则类型为 `defer_productive_route_review`。候选生成器从轨迹中统计周期复查与同一步 Monitor 进展反馈，为出现这种组合的 benchmark 生成有条件的复查延后假设。它使用预定义的规则语法和数据选择作用域，属于受限策略搜索，不调用元模型编写任意代码。

运行时要求当前 Monitor 已经通过生产校验，明确给出 progress 和当前动作 effective，E/F 与活动路线一致，并存在明确 success 执行回执。必须没有未解决错误、循环、恢复、目标缺口、验收或强制控制检查。满足时仅延后周期 Planner 一帧，之后直到 Planner 实际完成前不再延后。Converter、Monitor、Solver、Critic 的原调度保留。

`shadow` 执行守卫、记录假设决策，返回原调度；`enforce` 才改变 Planner 标志。未配置策略时保持原行为。每个任务构造新 Agent 和新目录；跨任务复用策略配置，任务状态与延后计数不继承。

## 使用

在本目录使用 Node >=22。下面命令只运行本地代码，不发模型请求、不执行 GUI：

```powershell
node cli.mjs cycle --traces ../yz-log-review-20261030/snapshot/attempts --out artifacts/my-cycle
node cli.mjs demo --out artifacts/my-demo
node --test tests/*.test.mjs
```

`cycle` 冻结运行源码哈希、分析历史轨迹、生成候选并注册一个 shadow 候选。没有支持信号时明确 abstain。历史终态快照只用于问题诊断，不能充当逐调用入口。生成候选不等于已发现可节省调用。

`demo` 用明确标为 synthetic 的三份机制样本演示：符合条件时延后；unknown 和 failure 回执维持原调度；晋级因缺真实证据被拒绝。正向分歧标为 `needs_interaction`，不继续喂历史截图。

为独立的新任务导出 shadow 配置：

```powershell
node cli.mjs export-config --registry artifacts/my-cycle/registry.json --candidate artifacts/my-cycle/candidates/CANDIDATE.json --base-config PATH_TO_EXISTING_CONFIG --mode shadow --out artifacts/new-shadow-config.json
```

此命令仅创建新文件。模型、推理档位、费用配置全部继承已有配置。使用本目录 `yz_source/python/suz_agent.py` 的 `SUZAgent` 运行新任务时，这些配置经 Python Bridge 到达真实 Node 控制器。请保持原 benchmark 驱动的回执真实性，unknown 不得改成 success。没有测试证据时 `registry.active` 为空，`--mode enforce` 导出会被拒绝。运行器不会偷偷读取或热更新 registry；每个任务启动时冻结版本。

启用采集后，真实 RPC 在调度覆盖之前记录 `schedule-cuts/*.json`。截图仍在原任务 `frames/` 中；切片记录完整状态、原调度、实际运行源码哈希和配置。采集写入失败将终止 RPC，避免重复提交已发生的状态变更。源码与传入锁不符时拒绝初始化。

## 大嗨测试接口

手工确定正常/问题类别和 development/holdout 分组，写一个输入清单：

```json
[
  {"path":"ABSOLUTE_RUN/schedule-cuts/000001-HASH.json","label":"normal","split":"holdout"},
  {"path":"ANOTHER_RUN/schedule-cuts/000003-HASH.json","label":"problem","split":"holdout"}
]
```

```powershell
node cli.mjs freeze --inputs inputs.json --out artifacts/frozen
node cli.mjs replay --manifest artifacts/frozen/manifest.json --candidate CANDIDATE.json --out artifacts/offline.json
```

冻结命令复制原始输入和全部已归档截图，检查哈希和任务分组泄漏；不重写源轨迹。回放使用实际 SUZController 的 schedule。基线移除策略状态，候选将 shadow 绑定显式改为 enforce 并保留延后额度，其余任务与证据状态保持一致。报告记录这个局部反事实处理。只接受捕获的基线调度可以原样复现的输入。

离线回放只检查调度范围与守卫。它不调用模型、不声称语义验收通过、不代表完整题成功率。发生调度分歧即标记 `needs_interaction`，必须用新模型调用及真实后续观测验证，禁止回灌分叉后的历史截图。

## 晋级证据

```powershell
node cli.mjs promote --candidate CANDIDATE.json --offline artifacts/offline.json --manifest artifacts/frozen/manifest.json --validation paired-validation.json --registry REGISTRY.json --out artifacts/promotion.json
node cli.mjs rollback --registry REGISTRY.json --reason "发现留出任务回退"
```

`promote` 重新执行源码与冻结输入校验及离线回放，再检查外部实际运行器产出的配对验证证据。第一版提供证据接入与检查，不自动启动完整 GUI 评测。候选影响后续交互，因此晋级需要独立完整任务的官方结果；局部模型通过不能替代它。

验证文件必须绑定 `candidate_sha256`（canonical JSON SHA256）和 `manifest_sha256`（原文件字节 SHA256），包含 `pairs` 数组。每对包含 `task_id`、`split:"holdout"`、`label:"normal"|"problem"`、`synthetic:false`、`model_config_equal:true`、`initial_state_equal:true`，以及 `baseline`/`candidate` 两臂。两臂均需：

- `ledger_closed:true`、`engineering_failure:false`、`production_gate_pass:true`、`total_cost`、`official_score`、`model_calls`。
- `artifacts` 下的 `raw_responses`、`ledger`、`production_gate`、`official_result`、`run_config`、`initial_state`，每项含相对验证文件的 `path` 和原文件 `sha256`。
- responses/ledger 使用 YZ 原生 JSONL。账本按请求 ID 取最后状态，所有请求必须 settled 或 not_sent，实际费用和返回数量必须匹配摘要。
- `production_gate` 为实际完成门控回执 JSON，包含 `task_id`、`allowed:true`、`policy_hash`（原版 null，候选为策略哈希）；`official_result` 包含 `task_id`、`official_score`、`outcome_kind:"agent_completed"`。
- `run_config` 为冻结的完整运行配置 JSON，至少保留 `solver_model`、`role_model`、`max_output_tokens`、`reasoning_effort`。验证器仅移除 `evolution_policy`、`evolution_mode`、`capture_evolution_cuts`、`evolution_source_sha256` 四项干预字段，再要求其余配置完全一致。`initial_state` 为配对重置环境的身份清单，配对字节一致。

验证器检查证据内容与摘要、费用闭合、开发与留出隔离、真实正常/问题覆盖，要求每对官方分数不降且费用不增，至少一对有改善。数据来源仍需要受信任的评测运行器；JSON 本身不能证明实验确实发生。缺证据或效果回退会拒绝晋级。rollback 清空 active，之后使用原配置运行无策略基线，保留历史记录，不修改正在运行的任务；它不会自动退到前一条候选。

## 当前结果与限制

查看 `artifacts/implementation-status.json`。已有历史素材中没有明确成功执行回执，不能据此证明这条策略能触发或降低调用。需要新版本 shadow 切片才能评价激活覆盖。若真实运行仍没有满足条件的机会，应放弃这条假设，或以独立证据设计下一种策略；不能为了获得收益放宽回执和验收要求。

跨任务传递的内容仅有经过版本管理的运行策略。当前任务的答案、页面状态、证据和记忆不写入策略库。有限规则搜索、零模型回放、完整评测证据分别记录。
