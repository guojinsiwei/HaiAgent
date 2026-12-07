> 2026-11-03：此调度候选已按用户要求撤回，实验记录保留。后续实现见 `../yz-harness-evolution-v03-20261103`；最新真实测试和覆盖检查见 `real-test-20261103/RESULTS.txt`、`coverage-20261103/RESULTS.txt`。

# YZ Harness Evolution 0.2 修复候选

本目录独立于被撤下的 `yz-harness-evolution-20261103`，基座仍为本地 YZ 0.6.0+delivery1。未替换正式 0.6.1 运行版本、启动 GUI 或修改历史成绩。

## 修复内容

旧策略要求 success 执行回执，而 OSWorld 原运行器固定提供 unknown。新版策略 `schema_version:2 / defer_observed_progress_review` 保留执行结果的不确定性，以当前真实观测和已接受的 Monitor 语义判断决定是否延后周期规划。

它需要以下条件同时成立：

- 原调度此刻确实要求 Planner，触发为 route_window；正在正常 solving。
- 当前 Monitor 已经过生产 apply，判断 progress/effective，引用的是当前 E。
- Monitor 接收到动作前后原图；E、活动路线、动作及两张图的绑定一致。
- 归档图像身份发生变化，已知像素哈希相同时拒绝。图像变化本身不等于任务进展，语义判断仍由 Monitor 给出。
- 执行回执可以是两处一致的 unknown 或 success；failure、缺失、不一致仍拒绝。程序不重写任何回执或证据。
- 没有循环、错误、目标缺口、恢复、完成候选、验收或强制控制检查。

仍只允许延后一帧，之后必须实际完成一次 Planner 才能重置额度。其他角色及验收门控保持原样。旧 v1 协议保留用于回归对照。

第二项修复是候选生成。旧版把“同一步的周期规划标签”和“同一步的进展反馈”直接配对，无法区分语义探索和后续验收恢复。原控制器的 releaseCritic 也会排入 route_window，因此该标签不单独证明可以跳过规划。新版实际 CLI 只从精确调度前切片中生成候选，并且只使用 development 分组。历史终态快照继续用于诊断，默认不生成可登记候选。holdout 不参与生成；合成输入默认排除。

`evolution.mjs` 内旧 `propose` 导出仅为 v1 回归兼容保留。v2 实际候选入口是 `observed-evolution.mjs` 的 `diagnoseFrozenCuts` 和 `proposeObserved`。

## 使用

```powershell
# 对旧日志诊断：缺精确切片时会明确 abstain
node cli.mjs cycle --traces ../yz-log-review-20261030/snapshot/attempts --out artifacts/new-history-check

# 创建观察配置，不执行任务，保留模型/预算等原配置
node cli.mjs prepare-probe --base-config EXISTING_CONFIG.json --out NEW_SHADOW_CONFIG.json

# 按原环境驱动运行独立开发任务后，选定正常/问题及development/holdout切片
node cli.mjs freeze --inputs INPUT_LIST.json --out NEW_FROZEN_DIR
node cli.mjs cycle --cuts NEW_FROZEN_DIR/manifest.json --out NEW_CYCLE_DIR

# 合成机制演示，不能生成生产候选或晋级
node cli.mjs demo --out artifacts/new-mechanism-demo
node --test tests/*.test.mjs
```

INPUT_LIST 中每行包含 `path`（原任务 schedule-cuts 下的完整切片）、`label`（normal/problem）和 `split`（development/holdout）。冻结时复制输入和原图并核验哈希。观察配置使用 shadow：原调度不改变，只采集覆盖之前的精确状态。prepare-probe 用于收集研究输入，不代表策略通过晋级。

完整验证和晋级接口仍由 `cli.mjs promote` 提供。真实模型返回、实际门控、原始账本和官方结果必须分别保留。发生首次新动作/观测需求即停止局部回放；完整任务验证需要真实重置环境。合成候选即使随后提供真实样式的回执，也被显式拒绝晋级。

## 目前验证范围

`artifacts/repair-mechanism/` 为7个合成状态对照。状态通过实际生产控制器协议形成，周期规划由动作计数自然触发；角色返回为注入数据。

旧策略改变0个调度；新策略改变2个符合条件的调度（1个development、1个holdout），其余5个保持原调度。失败回执、未变化图像、没有当前已接受Monitor、正在完成验收、原生机制已经覆盖的场景均保留原行为。所有执行回执和证据保持原值。

该结果证明 unknown 接口不再使策略永久不可达，以及硬边界仍起作用。它没有证明真实模型判断可靠、节省了实际调用或提高整题成功率。

真实历史重新分析后，v2没有依据终态快照生成生产候选。尝试只读访问已有实验服务器取回精确冻结输入时，SSH连接超时；未获取新的模型验证输入，未发起真实模型调用。详细状态见 `REPAIR-RESULTS.txt` 与 `artifacts/repair-status.json`。
