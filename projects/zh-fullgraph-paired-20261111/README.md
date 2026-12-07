# ZH_A / ZH_B 共用完整 Graph 执行器

本轮用户授权两组从头重跑。A 初始仅有 Solver 模型角色；B 初始采用原 YZ 完整主工作流，保留 Converter、Planner、Monitor、Critic、完成核验、档案补证和恢复。契约审核已显式成为 `review_contract` 节点。A 的 dispatch、capture、finalize、yield、recover 是执行操作，不额外调用助手角色。

两组当前共用同一份 `releases/v2/source`，各自持有独立 Registry 和轨迹，原 `source` 留作初次启动记录。唯一算法差异是初始 Graph。题单、顺序、进化/测试划分、GLM-5.3-Flash/low、局部记忆、跨任务任务经验关闭、每四条有效训练轨迹学习、真实片段配对验证与原共享资源和累计账本均保持一致。工作流可以继续进化，包括由 A 增加 Critic。测试阶段冻结最终版本。

`source/additive/graph.py` 定义完整图契约和两个起点。节点可控制角色、条件、补证、恢复、提交与等待新观察；底层共用原生状态与证据执行器。图没有失败终止模式；Solver 的 FAIL 被拒绝并进入同帧修复。协议/工程错误保留独立终态；外部资源上限通过当前状态评分结束，不向环境提交 FAIL。

发布继续采用原 `local_executable_trial` 协议。父版本和候选使用同一份真实训练片段的冻结输入，先核对原请求前缀，分别运行原生执行器，在第一次 GUI 请求处结束，GUI 不执行。该验证检查协议与可执行性，`quality_gain_proven=false`。模拟诊断不能进入真实发布。

旧 `zh-no-memory-batch-20261110` 和 `zh-a-batch-restart-20261111` 已设置暂停标记，在途进程已退出，旧结果、费用和预留保留。新生产根为学校 `/data/share/lizh639/zh-fullgraph-paired-20261111`。运行状态以该根 A/B 下各平台的 `progress.json`、逐题结果、Registry 和更新记录为准。

离线检查：新增八项成对机制回归通过；完整执行器和冻结前缀二十项原生回归通过（显式契约审核新增回复已补齐原模拟器夹具）。A/B 在 OSWorld 和 WebArena 的四项真实 GUI 预检均通过，每项 1 个诊断动作、0 次付费请求，取得官方评分并完成原始请求前缀一致性回放。诊断结果不计训练。Web 官方答案提取器另已核验保留完整结果对象和 `error_details`。

正式四个协调器已于 2026-11-11 启动，回执为 `ACTIVATION.json`；`VERIFY.json` 保存启动前源码锁、题单与配置同一性、28 项离线检查和四项真实 GUI 检查。只读 `export_status.py` 可导出当时进度、真实模型响应数与各角色调用，不启动实验。`RUNTIME-RECEIPT.json` 是带时间戳的运行快照，实时状态仍以服务器为准。初始化、等共享容量和诊断模型调用均不能计为正式解题。

启动后追加发现原生 OpenCUA 坐标转换器会丢掉带坐标滚动调用的第一个位置参数，Web 因此产生 `scroll() missing ... clicks` 工程终态，OS 也存在一次任务内的错误动作。`V1-SCROLL-IMPACT.json` 记录实际预测动作证据，原结果和费用保留。修复位于独立 `releases/v2`，通过 AST 仅转换坐标并保留其他参数，维持原坐标公式和普通点击输出形式，拒绝缺少滚动量的动作。

v2 的 41 项离线检查，以及 OS/Web 各一次零模型真实滚动预检均通过。旧派发器按确切 PID/start/argv 退役，存活 worker 的继承执行锁已逐一证明，未向付费 worker 发信号。四个队列已完成交接，正式入口为 `releases/v2/batch.py`，以 `HANDOVER-v2.json`、`ACTIVATION-v2.json` 为准；不要恢复旧入口。

恢复器按原派发顺序接回终态和未满四题的学习批次。7 份 Web 滚动工程失败的结果 hash、全部请求结算和清理证据已核验，只解除后续派发阻塞；失败记录保持 null，不加入有效训练，不重放原题。OS 的受影响任务原官方结果和错误动作另行标注保留。`FINAL-VERIFY-v2.json`、`RUNTIME-RECEIPT-v2.json` 记录交接后的同源执行器和实际状态：四个协调器均存活、无 blocked，按共享容量继续派发。部分任务仍需等待资源，快照不能代表后续实时进度。
