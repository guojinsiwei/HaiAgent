> 版本命名更新：服务器已评测的 SAGE 3.0.3 现称 **SAGE v4**，冻结归档见 `../releases/SAGE_v4`。扩展自进化实现位于独立项目 `../SAGE_v5`。原实验代码与记录保留。

# SAGE 3.0

SAGE 是基于截图的五角色 GUI 协作系统。当前实现独立编写，动作协议采用 OpenCUA / PyAutoGUI 的已有约定。模型客户端使用 OpenAI SDK，图像处理使用 Pillow，桌面运行和评分调用官方 OSWorld 接口。

当前工程修订版本为 3.0.3（已回退）。

本次工程整理及验证记录见 [CHANGES.md](CHANGES.md)。

## 安装与入口

```bash
python -m pip install -e .
sage --help
```

`sage`、`sage3`、`python -m sage3` 都进入当前版本。1.x / 2.x 的源码、测试和重现说明在 `legacy/`，历史实验及冻结部署快照在 `runs/`。实验快照以其 source-pins 为准。

## 单题与批量实验

先安装官方 OSWorld 并准备 VM。通过环境变量 SAGE_BASE_URL 和 SAGE_API_KEY 配置模型服务。

```bash
sage --task task.json --path-to-vm /path/to/Ubuntu.qcow2 --case-version benchmark-model-vm-revision --out runs/single-001
sage --manifest tasks.json --path-to-vm /path/to/Ubuntu.qcow2 --case-version benchmark-model-vm-revision --jobs 3 --out runs/batch-001
```

`tasks.json` 是官方任务 JSON 文件路径数组，路径相对于清单文件解析。单题和批量都使用 `experiment.run_case`，批量使用每题独立的 DesktopEnv 和模型客户端。资源准入可由 SDK 的 create_desktop 回调接入宿主调度器。新批次使用新的输出目录，同目录重复启动会拒绝。

surf 的已验证 VM 桥可通过同一入口接入。清单支持包含 tasks、settings、graph、repair 的冻结 JSON 对象，`--config` 和显式 `--graph` 可覆盖配置。桥的源码哈希会加入环境版本标识，资源分配、官方评分与 VM 清理由桥提供。

```bash
sage --manifest selection.json --bridge /path/to/pinned/vm_bridge.py --bridge-sha256 BRIDGE_HASH --case-version benchmark-model-vm-revision --jobs 3 --out runs/surf-next
```

默认配置来自 `core.Settings`，GLM 为 glm-5.3-flash，每角色输出上限 8192、温度 0、推理强度 low，每题 50 个逻辑动作、150 次项目调用。`--config file.json` 可覆盖 settings、graph、repair，`--graph graph.json` 可进一步指定协作图。

配置优先级为默认值、清单配置、`--config`、显式 `--graph`。settings 和 repair 按字段合并，省略字段保留已有值；graph 必须完整提供四条路径并整块替换。`repair: null` 显式关闭辅助修复，优先于 `--repair-actions`。例如清单限制 10 次调用时，`{"settings":{"model":"other-model"}}` 仅更换模型，调用额度仍为 10。

SDK 单题入口是 `run_osworld`，借用的 VM 由调用方关闭；`run_case/run_batch` 管理工厂创建的 VM 和客户端关闭。初始化、模型、GUI、评分及清理失败均保存独立状态。GUI 必须有成功的控制器回执，未知派发不会自动重试。当前 Ubuntu/X11 客机的 Unicode、多行或包含制表符的输入使用已安装的 Tk 剪贴板，持有 CLIPBOARD/PRIMARY 并在粘贴期间处理选择事件，无需 xclip/xsel。末尾换行转换为显式 Enter，保留地址栏导航及终端提交语义。单次请求超时会按剩余实验时间收紧，外部 VM 操作的强制墙钟截止由宿主执行器负责。模型传输错误记录异常类型链与未知用量，保留不自动重放规则。

## 五角色与图进化

Converter 提取任务义务和约束，Planner 维护路线，Solver 选择动作，Monitor 核查实际效果，Critic 对原始任务和证据验收。默认图为：

- begin — Converter → Planner → Solver
- advance — Monitor → Solver
- recover — Monitor → Planner → Solver
- finish — Critic

图可以修改边和调用顺序，五角色均保持可达。Monitor 提出新障碍后，会在需要时触发新的 Planner，即使本轮已经在 Monitor 之前调用过 Planner。

原始任务持续传递给 Planner、Solver 和 Monitor，优先于 Converter 的摘要；约束必须逐字引用原始任务。额外的引号包装仅在能还原为原文子串时规范化，无法对应原文的推测或改写从硬约束摘要中过滤，并完整记录原回复和规范化结果。原始任务仍完整传递。Monitor 可维护跨导航保留的子目标检查点，Planner 同时接收检查点和已失败路线。传给角色的检查点只含 item/status/evidence；frame/action 来源由运行时独立维护，模型回传这些字段会被忽略。

Critic 首次验收时从原始任务独立生成检查项，不接收 Converter/Monitor 结论或完成声明；随后逐项检查当前证据与声明。所有检查项均有肯定证据才能通过，并须引用Critic实际看到的帧；未展示的旧帧需要先请求查看。再次验收复用检查项，仍需新的 GUI 证据。不可行声明同样经过 Critic 核验，通过后向官方环境提交 FAIL，再调用官方评分；未获确认的重复声明会有界停止。

运行器支持完整的字面 GUI 动作序列，逐动作执行、截图和计步，序列结束后进入 Monitor。任何执行错误立即终止剩余序列，重新规划会取消旧队列；总动作和调用上限保持。SDK 的 parse_sequence 返回完整序列，单动作 parse 接口遇到多动作会明确拒绝，避免静默丢弃步骤。显式序列内的重复按键照常计步；键盘/文本输入的同屏重复采用精确帧标识。重复操作的恢复最多连续两轮，失败路线会提供给 Planner/Solver；仍无法推进时记录 stalled，独立于协议格式错误。


Token 优化采用一次任务转换、有效计划复用、近期交互状态、按需历史截图和精确匹配的 Monitor 缓存。输出预算保持完整。动作协议集中于 actions.py，支持标准 PyAutoGUI 代码块和已有 JSON 变体，坐标使用原始截图像素。

`evolution.evolve(parent, training, validation_ids, model, screenshot, evaluate, out)` 提供图学习闭环。训练轨迹通过 `Trial.from_run` 与官方 grade 关联，evaluate 回调在独立验证题上实际运行父图和候选图。完全成功数和总分均不得下降，质量持平时要求项目 Token 减少，质量改善可以接受成本增加。回执保存在新目录，验证通过的 approved.json 可用 `Graph.load` 加载到后续任务。任务内图保持固定。

## 实验辅助修复与账本

添加 `--repair-actions` 可启用同一 API 的动作与角色 JSON 格式恢复。每个错误最多两次、每题最多八次修复，两类恢复共享这份独立辅助预算。项目统计五角色，修复调用另计，实际总开销保留。

- project_calls / project_tokens — 项目用量
- assistance_calls / assistance_tokens — 实验辅助用量
- total_calls / total_tokens — 实际总消耗

历史 calls/tokens 字段继续表示总消耗。记录保留未知用量，成功率使用官方评分。不同修复配置会产生不同的实验比较标识。

批量实验结束后自动输出 summary.json、results.csv 和 repair-cases.jsonl。单题记录包括 result.json、grade.json、events.jsonl、截图及 repairs.jsonl。SDK 使用 `repair=RepairPolicy()` 时需提供 Trace。

`experiment.collect(path)` 和 `accounting.snapshot(path)` 均接受单题目录（根目录下有 grade.json）或批次目录（measured/<任务>/grade.json）。collect 另写 summary.json 和 results.csv。收集范围不递归扩展到备份或补测；同一根目录同时包含单题和批次成绩时明确拒绝，避免误合并。result.json 记录方法终态与用量，grade.json 记录官方评分和实验生命周期；官方成功率以 grade.json 为准，episode_status 保留方法终态。

维护层由 ProtocolRecovery 统一管理，兼容原 ActionRecovery 导入。repair(...) -> Action | None 只恢复一个字面动作，动作序列会被拒绝；正常运行通过 actions.parse_sequence 处理完整序列。repair_role 处理完整 JSON 外的文字或未关闭围栏，并要求候选与原回复的可验证内容完全一致；缺少字段、证据、重复键、歧义对象和不满足 Critic 验收条件的回复不交给服务补写。角色修复不接收截图或任务规划，不能更改判定和证据。日志区分角色/动作案例，修复请求均按辅助用量记录。

```bash
python -m sage3.maintenance --runs runs --out local-repair-cases.jsonl
python -m sage3.accounting --runs runs/new --baseline runs/old --out accounting.json
```

accounting 支持当前统一事件日志和历史 provider.jsonl，重新计算账本时保留原始实验结果。

## SDK 接口

`sage3.Environment` 与 `sage3.Model` 是结构化类型接口，外部适配器按方法约定实现即可。环境提供 `observe() -> bytes`（原始 PNG）和 `execute(Action) -> None`，执行须等待回执，失败或不确定派发抛出异常。模型提供 `complete(role, state, images) -> Reply`，images 为带标签的原始 PNG 列表，Reply 保留供应商 Token 用量。模型如暴露 settings，须与运行配置一致。

模型可实现 `set_deadline(float)` 接收基于 time.monotonic() 的绝对截止时间；Session 通过此能力设置剩余请求时限，兼容只提供 complete 的适配器。`run(...) -> Result` 借用环境和模型；`run_case/run_batch` 负责关闭工厂创建并提供 close 方法的资源。桌面工厂返回原生 OSWorld DesktopEnv 或兼容对象，随后由 OSWorldEnvironment 转换为上述环境接口。

## 代码结构

| 模块 | 职责 |
|---|---|
| runtime.py | 五角色状态、协作图调度、进展和循环处理 |
| roles.py | 角色提示词及 Converter / Monitor / Critic 回复校验；Solver 协议引用 actions |
| interfaces.py | 模型、GUI 环境及可选截止时间能力契约 |
| session.py | 请求准入、预算和响应计量 |
| records.py | 持久化轨迹与三类用量字段 |
| actions.py / client.py | 动作协议及模型 API |
| osworld.py | 官方环境动作、回执和评分 |
| surf.py | 现有 surf VM 桥的资源生命周期适配 |
| experiment.py | 单题、批量、资源关闭及统一归档 |
| maintenance.py / accounting.py | 辅助恢复、案例导出及历史账本核对 |
| core.py / evolution.py | 配置、图契约、候选验证和发布 |

## 验证

```bash
python -m unittest discover -s tests -v
```

设置 SAGE_TEST_CHROMIUM 指向已安装的 Chrome/Chromium 后运行真实浏览器集成测试。测试替身验证工程闭环，真实解题能力和 Token 收益以实际基准结果为准。历史测试按 legacy/README.md 单独运行。

## 历史错误迁移审计

analysis/zhb_audit.py 只读提取已知 ZH_B 根目录的结果、模型回复与原生/辅助日志，标记缺失证据、用户停止、环境与传输故障。analysis/replay_zhb.py 将原始动作文本在指定的旧解析器快照与当前解析器间做零执行对比。完整语料存于被忽略的 runs 目录，主代码不依赖这些历史目录。迁移回归在 tests/test_zhb_regressions.py 中独立实现。
