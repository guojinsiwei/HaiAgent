# V7 执行循环与规划恢复修复

本轮修改：`src/observation-guard.mjs`（新增）、`policy.mjs`、`workspace.mjs`、`semantic-planner.mjs`。历史 V7 和 candidate1 快照保持原样。

执行控制直接接入 Policy 的 before/observe，观察记录随现有 Policy checkpoint 保存，跨路线、advisory 和恢复保留。已知相同工作区的同一完整观察出现三次后，继续执行同动作会得到明确拒绝、原证据 ID、返回摘要和继续求解指示。没有生成假执行回执，没有宣布任务失败或减少整题预算。

Python 临时脚本只归一化在同一命令中创建并执行的数字文件名，脚本体保持。显式依赖 `__file__` / argv 的脚本不做此处理。另有严格的小范围静态规则：空列表经字面 range 单循环中单次 append 构造，无其他使用、别名和控制流时，超出已知列表长度的切片上界等价。规则不泛化删除数字，也不把未知输入当成相同输入。

网络、Git 元数据和其他外部动态操作不视作可缓存文件观察。同一网络/Git 查询紧邻三次返回相同内容，或获 Monitor 支持的停滞判断后，60 秒内要求改变查询、来源或检查阻塞条件；允许后续刷新、实际 edit/write/后台启动介入后的复查。普通 read/metadata 不清除等待。随机采样、进程/日志轮询不按网络回退处理；变化中的网络返回在没有停滞判定时放行。后台 launch/poll/final 的长任务回执和不完整返回不建立这一重复成功依据。显式的 measured experiment、有效 evidence-linked retry 保留。

Planner 的缺字段、引用错误提供对象索引及字段名；精确重复 retained premise/mechanism 可以合并为同一旧路线的当前评价，不增加虚假路线，也不覆盖定义。所有引用在合并前校验，不能通过别名隐藏伪造 ID。无当前合法评价时不再用旧评分自动换路，pending 修复保留。协议错误按原 cooldown 重试，不扩大到 32 个动作；初始需要新路线，后续可选择已经当前重评的保留备选。

验证命令：`node --test HLD_cli/tests/v7-observation-recovery.test.mjs HLD_cli/tests/hld-public-contract.test.mjs`，16/16 通过。测试直接读取已下载真实轨迹：

- db-wal 331 条原始回执回放，压制至少 310 条重复执行；恢复并切换 advisory 后仍不能绕过；真实工作区变化与新动作放行。
- FEAL recovery 的 49 次改名探针，前三次观察后压制 46 次。
- FEAL 首次 84 次超界切片/改名探针，前三次后压制 81 次；改变真实样本数量或有效切片范围会得到新动作身份。
- 背景轮询、缺失/取消/不完整回执、指标实验、有效新证据重试、Git 元数据介入、动态查询稍后刷新均有负例。
- 规划错误没有部分覆盖路由；非法证据引用在重复路线合并前仍拒绝；陈旧评价不产生 fallback switch。

与原 policy.test 合并检查时 37 项中只有原基线已知的 `proof is bound to exact native arguments, one-shot` 失败；该测试原先就在 34 个已知失败中。此结论不代替主流程的完整差分检查。

离线回放检验的是执行准入与恢复状态，不能单独证明模型在反馈后能提出有效新方案。后续付费真实模型续跑需要检验新动作的实际内容和证据增益。

## 全量真实时间回放

脚本 `scripts/replay-v7-all-trajectories.mjs` 遍历近期21条正式尝试和8条历史V7参考，用每个原事件时间驱动 Date.now，防止把数十分钟压成一秒而夸大网络重复。仅允许的动作接收原回执，被拒绝的动作不喂回；后续历史事件只是条件输入，不声称构造了一个正确的反事实解题结果。

`all-trajectory-replay.json` 保存全部29条统计、拒绝事件/原始行号/完整命令和最终源码hash。实际有执行证据的动作2681条，其中1967放行、714拒绝。修复版WAL317次、视频71次、FEAL首次81次，恢复56次（含49次改名组中的46次）被拒绝。全部128个native edit/write动作放行；历史工作区发生变化的动作拒绝0；已标记public_check_passed拒绝0。成功题中被拒绝的动作均人工核查为重复参数扫描或WAL字节检查，不含最终产物写入或最终验证。

FullTask真实接线也验证通过：guard拒绝立即排队replan、任务不结束、usage预算计数不变；Policy checkpoint恢复后guard状态相同。固定回放的714次拒绝不能直接当成真实任务节省的Token或成功率。

## 生产 V3 协议与 host 回归补验

`tests/v7-planner-v3-repair.test.mjs` 在 HLD_PLANNER_PROTOCOL=3 下直接把 raw JSON 传入 accept，4/4通过。真实 db-wal 第一次 Planner 响应两条路线都缺 abandon_when：分别定位第0条、第1条，补齐后接受；初次拒绝不部分修改注册表。另验证重复 new_routes 能转为保留路线当前重评、已停滞旧路不能借新ID重选、路由/评价/顶层未知引用仍拒绝且状态不变。

broad 的新增 `EC dynamic command uses output-side intervention` 失败经检查是 reason 字符串升级：原行为“前三次执行、第四次拒绝、真实执行数3”均通过。更新测试为新原因，并增加 executed=false、workspace_verified=false、external_state_verified=false 的约束，真实 host 单项回归通过。没有通过放宽执行次数消除失败，稳定产品源码未改。日志为 planner-v3-tests.txt 和 dynamic-host-test.txt。
