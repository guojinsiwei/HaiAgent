# 近期轨迹：语义规划与循环治理的只读审计

审计时间：2026-12-02。审计语料来自 `corpus/manifest.json`，逐条扫描 21 条近期正式 job 和 8 条历史 V7 匹配参考的全部 KZ JSONL。29 条预检由主审计单列，不混入解题行为统计。没有运行模型、原命令或新实验；只新增此审计与离线统计脚本/JSON。

## 已确证的主问题

### 1. 停滞被发现了，执行端仍连续放行同一个动作

当前修复版 db-wal 的 331 条 `executed:true` 原生回执只有 10 种完整命令。两条 Python WAL 检查分别真实执行 204 次、119 次；各组的 callId 全部不同，各次 `complete:true, exitCode:0`，stdout/stderr 与工作区 before/after 指纹逐字相同。这里是实际重复执行，不能解释成重复记账或同一回执被引用多次。

该轨迹 Monitor 12 次判定中有 **11 次 stalled**；触发了 12 次 `repeated_observation_loop`，完成 11 次路由切换（5 次 Planner 认可、6 次旧评价回退）。**全部 11 次切换后的前两个原生执行仍是切换前那条 WAL 检查。** 各阶段只更改了路线状态和文字建议。

确证代码链：

* `src/semantic-planner.mjs:104-114`：`before()` 只在 reconnaissance/planning 阶段拦截；solving/degraded 的动作无路线落实约束。
* `src/semantic-planner.mjs:165-176`：重复观察只 queue 重规划；注释也明确其不限制动作。
* `src/semantic-planner.mjs:292-300`：切换更新 active/phase/history，重置 protocolFailures；未定义可检查的“下一动作要带来什么新证据”。
* `src/policy.mjs:299-305`：成功动作复用分支未命中后，启用 semanticPlanner 即 `semantic_route_action` 放行。db-wal gate 统计为 329 次该原因 + 1 次 native_repair_admitted，没有一条重复命令被挡住。
* `src/plugin.mjs:344-374`：dispatch 后进入 `await next()` 实际原生执行；非缓存返回。独立 callId + native outcome 与此一致。

原始证据文件：
`corpus/tb2-hld-v7-cli-paired5-20261202/jobs/tb2v7cli-03-hld-new-db-wal-recovery/db-wal-recovery__RacdZPD/agent/live/kz/4282f19b43717245239b55d0e7b78dc91be7e6bb8454f01f1eccf3659628b2b5.jsonl`

关键行：E6 第75行至 E209 第2131行（204次同命令）；E213 第2170行至 E331 第3382行（119次同命令）；第299行 D1→D3，第309/319行 E31/E32又执行旧命令；第2627行 D11→D12，第2635/2646行 E255/E256又执行旧命令。

### 2. 成功观察缓存覆盖面过窄，Python/复合 shell 观察全部绕过

`src/commands.mjs:18-23` 的 `literalFileRead` 只接受字面 `cat/head/tail/wc`。`src/full-task.mjs:136` 仅以该函数决定 `reusable`。`src/workspace.mjs:19-30` 对复合 shell、Python `-c`/`-m` 返回空依赖列表；`src/policy.mjs:285,299` 又要求非空、完整覆盖的依赖。

所以即使 db-wal 已经有数百份可靠同状态/同输出回执，`cd /app && python3 -c ...` 也不会进入成功结果复用分支。这是已知确定性文件观察的复用缺口。修复时不能将任意 Python/网络操作都当作可缓存纯读；需要明确可验证的输入、作用范围与状态条件，并允许真正改变条件后的检查。

### 3. Planner 协议失败太频繁，错误恢复延后了有效行动

| 组别 | Planner 请求 | 被协议/路线校验拒绝 | 比例 | 旧评价回退换路 |
|---|---:|---:|---:|---:|
| 新配对 V7 对照 5 题 | 59 | 17 | 28.8% | 11 |
| 当前修复版 5 题 | 75 | 41 | 54.7% | 16 |
| 近期 V8 正式轨迹（包含中断/补跑） | 112 | 44 | 39.3% | 23 |
| 历史 V7 8 个匹配参考 | 48 | 8 | 16.7% | 1 |

这些组的题目/中断条件不同，表格用于覆盖审计与暴露普遍缺陷，不作为跨组性能因果对照。

当前 db-wal 27 次 Planner 有 21 次拒绝：18 次 `duplicate macro premise and mechanism`，2 次 `invalid or rewritten semantic route`，1 次无效 evidence_ids。第1次 raw response（上述 JSONL 第37行）缺 `abandon_when`；第2次 response（第108行）把记忆 M1/M2 放进只接受观察/控制 ID 的 `evidence_ids`。错误反馈统一为 `invalid or rewritten semantic route`，未指出字段、route index 或错误 ID，降低了修复可操作性。

`src/semantic-planner.mjs:232-239` 对新路线用整段 hypothesis+mechanism 的规范化文本做精确散列去重；既有定义、归档定义的完全重复会拒绝整次规划。`src/semantic-planner.mjs:211-213` 失败后重试冷却指数增长，默认4步上升到32步。`unavailable()` 在无 ready 备用路时保持原路线，普通执行仍放行（第303-315行）。因此实际形成“Planner 拒绝 → 原动作继续几十步 → Planner 再拒绝”的循环，db-wal D8 单条 WAL 检查累计131次。

去重校验本身有价值；问题在于失败恢复没有把字段纠正、旧路线重评、已证实无信息增益的动作限制接起来。应保留完整错误证据，给出精确字段诊断，不应靠降低预算或结束任务掩盖。

### 4. 文本路线变化与实际探索脱节，回退会使用陈旧评价

`src/semantic-planner.mjs:303-310` 的 `unavailable()` 直接从 `status==='ready'` 中按历史 suitability 选路；它没有要求当前证据重评，也未过滤 `assessment_source:'carried_history'`。正常 accept 分支第257-258行明确排除 carried_history，故回退与正常分支的证据准入不同。真实 db-wal 6次、video 9次采用 `fallback_last_evaluation`，事件正确标为 `semantic_validity:'unverified_fallback'`，但执行端仍据此继续。

此外 `select()` 对 `route_window` 下旧路设置 ready，其他触发设 stalled；相同旧任务没有跨路线保留“这条观察已无增益”的可执行状态。路由切换后三个重复观察计数从当前 route 重新积累，导致每条新路线都能先重复几次同动作。单靠 route coverage、switches、memory association 等计数无法证明有新探索。

### 5. 外部环境阻塞的重复搜索缺乏有用的新假设

当前 video 最常见的**完整命令**是同一 Bing 查询，真实执行 **90** 次；第二个本地 walkthrough 提取命令执行 **42** 次且输出/工作区全部相同。之前将 command 截成450字符的 phase-diagnostics 产生了91/46的合并计数，正式报告应采用这里的完整命令统计。

Bing 90次输出长度等动态细节变化，最大逐字相同回执组只有9次；字节级输出相等的循环检测容易被无关页面变化打断。`src/workspace.mjs:11-14` 外部状态识别仅覆盖列举的 shell 可执行名，Python urllib/Node fetch 的网络程序不在识别列表；文件指纹已知不能表示外部网络状态已知。当前缓存因 literalFileRead=false 未误复用这批网络操作，但循环判断仍过度依赖 stdout逐字相等。

轨迹仍有有意义的首次探测与备选下载路径；这些不应一律视为浪费。确证浪费集中在反复执行同一查询、同一解析、没有解决“获得指定视频”的前置事实。应追踪查询/来源/提取结果是否新增了任务证据，而非只看 exit0、字符串变化或路线文字变化。

## 继承问题与新版本放大

原 V7 对照 gcode 也有31次 Planner、17次拒绝，最频完整命令40次；近期 V8 gcode 20次 Planner、13次拒绝、最频命令35次；V8 FEAL recovery 也有同一完整命令20次。因此路线协议、弱动作约束和成功观察复用问题存在于旧框架。当前候选 db-wal 把它们放大到331条执行仅10种命令，是直接退化证据。

上述证据定位了失效链路；它没有单独证明压缩上下文导致 Solver 重复。该因果问题需要同一冻结版本的组件消融，不能从两条运行的差别直接定责。Critic 在 db-wal 全程0请求，11次换路发生在完成验收前，因此该题的严重退化不能归因于 Critic 的验收判定。

## 修复优先级建议（本轮未修改代码）

1. 在跨路线共享状态中记录已执行观察的输入、输出、目标状态和信息增益；可靠同状态观察可复用，复用结果明确标记为历史回执，不能伪造新执行。
2. 停滞后落实“下一个有区别的证据或动作”到执行前检查，并保留普通修复、改变条件后的验证以及明确的新假设通道；任务继续推进，禁止靠早停充当防循环。
3. Planner 的字段/引用失败给出精确结构反馈；避免错误反馈仅返回一个泛化字符串。重复路线可以进入显式旧路线重评流程，不能伪装成新路线。
4. 回退选择必须携带当前适用性和可执行差异；把真正新增证据、交付物进展作为路线效果统计，不能把切换次数当作有效探索。
5. 离线回放应验证原始不同 callId 的成功只读循环、跨路线继续旧命令、网络结果无关变化和持续协议失败；现有只覆盖完成回调的回放不足。

机器可复核的全部29条统计及事件行号：`semantic-raw-summary.json`。复核脚本：`semantic_audit.py`。
