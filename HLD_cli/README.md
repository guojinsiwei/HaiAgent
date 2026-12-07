# HLD V7 repair2

2026-12-02 16:56（北京时间）：修复版通过 496 项离线测试，2 项因本地平台跳过；8 项模型/证据验收通过，完整失败与复测记录保留。五题双组对照已在上一轮 V7 的 236 环境启动，两组均通过原生预检并已有真实模型回执。最新证据见 `verification/v7-repair2-20261202/ACCEPTANCE.txt`、`START-VERIFY.json`；使用 `scripts/v7-repair2-control.py` 读取进度，勿重复 launch。

本版本直接基于历史 HLD V7 修改，沿用官方 DSH 的模型、工具与执行循环。冻结对照位于 `.runtime/historical-baseline`；其 `full-integration.mjs` SHA256 为 `254de040efb63c4ed941b592808d4ad60ffc282ac20fb9ad072e2b2c5df3b448`。上一候选源码保存在 `.runtime/candidate1-before-v7-repair2`，历史成绩与轨迹保留。

本轮针对近期完整轨迹审计修复：重复观察在已知未变状态下被拒绝并触发语义重规划；网络查询保留短暂退避和刷新条件；规划器给出字段级错误；无效恢复尝试按目标和状态持久化去重。重复保护不会结束任务，生产回滚功能仍保持 V7 原配置关闭。

Critic 要求当前、完整、可归属的真实检查，并将公开要求绑定到原始回执。打印答案、哈希和弱检查不能直接证明正确。明确缺证据在本地返回具体后续动作；有效判断缓存可跨恢复复用，格式或传输错误不缓存。已结算的结构错误可经原计费路径修复一次，未知用量与网络失败不自动重放。完整原文行的引用可保留其实际位置；背景说明保留在任务中，明确行为、数值、输出及否定要求继续强制检查。

上下文投影保留当前任务、真实回执、未解决义务、探索结果和交付物，详细历史可经 `kz_history` 取回。8,000 字符限制只作用于结构面板。压缩仍使用 DSH 原流程和账本；确认输出截断后，下一次摘要最多使用 8,192 输出 Token，正常结束后回到 4,096。任务总请求和时间预算不变。

在项目目录执行 `node scripts/offline-gate-repair2.mjs` 可运行完整离线测试、29 条历史轨迹回放、真实状态投影和付费验收准备。测试解析器从工作区已有的同版本 DSH 安装解析两个缺失依赖，不下载或修改生产依赖。`verification/v7-repair2-20261202/offline-gate.json` 记录实际通过数、平台跳过项与源码哈希。

经授权执行 `node scripts/paid-check-repair2.mjs --paid`，可检查真实 Critic 接受/拒绝、恢复缓存、三个真实循环卡点的模型续答和 V3 语义规划。历史命令及续答命令不执行，续答通过只能证明模型能提出不同动作。累计请求、已知用量和估算费用记入 `paid-ledger.json`；失败与修复过程保存在 `batch-001..004`，最终门控为 `paid-gate.json`。本轮已完成 33 次请求的验收限额，无需重复执行。

`scripts/deploy-v7-repair2-paired5.py --deploy` 只接受两项门控均通过且源码完全一致的版本。新对照包含 distribution-search、fix-git、db-wal-recovery、extract-moves-from-video、gcode-to-text，每题冻结 V7 与 repair2 各一次，总并发 2、每组 1；共同使用 deepseek-flash、400 次请求、600 次工具、7,200 秒和每题 20 元上限，与上一轮新鲜对照一致。官方评分决定成功率，所有角色及压缩用量纳入 Token 比较。这五题用于诊断回归，不能作为全量 TB2 的代表性成绩。
