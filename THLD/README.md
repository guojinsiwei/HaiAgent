# THLD

THLD 是从零编写的终端自进化方法。DSH 负责模型通信、AgentLoop、终端工具、会话持久化和上下文压缩；THLD 负责终端证据滤网、条件角色协作和策略进化。源码与旧 HLD、SAGE 没有导入、复制、符号链接或运行时依赖。

设计参考 SAGE 的五职责协作与父子配对选择。视觉转换器在这里变成确定性终端滤网；Planner、DSH Solver、按需 Monitor 和 Critic 共用一个调用账本。首版使用单层条件路径，保留清晰的可进化边界。

```mermaid
flowchart LR
  Task[原始任务] --> Planner[Planner]
  Planner --> Solver[DSH Solver]
  Solver --> Tools[DSH 终端工具]
  Tools --> Filter[证据滤网]
  Filter --> Solver
  Filter --> Raw[不可变原文存档]
  Solver -->|停滞| Monitor[Monitor]
  Monitor --> Planner
  Solver -->|完成声明| Critic[Critic]
  Critic -->|需要补充验证| Solver
  Critic -->|通过内部检查| Result[方法结果]
  Train[训练轨迹] --> Propose[生成策略候选]
  Propose --> Pair[父子配对验证]
  Pair --> Frozen[冻结选中策略]
  Frozen --> Planner
```

## 运行

需要 Node.js 24 或以上版本、npm，以及当前平台的 Bash 或 PowerShell。依赖版本由 `package-lock.json` 锁定。

```sh
npm ci --ignore-scripts
npm test
npm run check
npm run demo
```

`demo` 使用固定模型回复和真实 DSH/终端执行，验证集成，不访问模型服务。学习演示同样没有真实模型调用：

```sh
node src/cli.mjs evolve --driver examples/learning.mjs --out runs/learning-demo-new
```

真实执行时，设置模型密钥对应的环境变量，修改 `examples/run.json` 的具体任务、工作目录、模型和新结果目录，再运行：

```sh
node src/cli.mjs policy --out my-policy.json
node src/cli.mjs run --config examples/run.json --policy my-policy.json
```

密钥只通过 `model.apiKeyEnv` 指定的环境变量读取。运行配置中的路径相对于调用目录。终端工具以当前用户身份执行；基准任务应由评测宿主提供独立容器或工作目录。每次运行使用新的结果目录，已有 `run.json` 会拒绝再次启动。

## 五个职责与效率设计

**Filter** 在工具结果写入 DSH 会话之前提取结构化表示。保留退出码、超时、错误标志、错误行、测试摘要、头尾和原始行号；连续重复输出、ANSI 样式及进度噪声得到缩减。完整文本只归档一次，模型可用 `thld_evidence` 按 `id/start/offset/limit` 回读。省略信息明确标记，滤网不会从文本推断任务成功。

原文存档保存的是 DSH 返回的完整工具回执。上游 shell 的输出本身有 1 MiB 上限；超过该上限时应将命令输出重定向到文件并按需读取，滤网无法恢复上游已经截去的字节。

**Planner** 默认使用 v2 策略：先由 Solver 收集两条不同动作的工作区观察，再规划；若前三次观察仍重复，也会进入规划以避免侦察循环。这是提示引导的侦察阶段，不是只读权限沙箱。每次规划比较两条候选路线，分别提供进展信号、放弃条件、评分和理由；选择最高分的合格路线，并向下次规划提供这两条候选和有界失败历史。v1 策略文件仍可读取。

**Solver** 使用上游 DSH AgentLoop。状态面板不再每步携带变化的证据索引；证据 ID 在工具结果中。状态变化通过 DSH 原生追加式快照传递，保留旧请求前缀，新指导覆盖旧指导的含义。历史快照由原生上下文压缩收敛，不再在会话前部原位替换。离线测试验证前缀稳定；供应商缓存命中率尚待未来授权实验确认。

停滞后的换路回复必须附带 `change:{dimension,before,after,reason,evidence}`，说明假设、解决机制或目标的关键变化，并引用本次实际展示的执行证据。相同路线、空洞的前后同值、未知证据或缺失字段会被拒绝；原路线继续保留，此处不额外调用模型修复回复。非停滞复核允许保留有效路线。语义对照由 Planner 判断，程序检查字段、文本差异和证据可见性，无法独立保证两条路线在语义上确实不同。

成功换路后只保留最近三条被放弃路线的摘要（原因与证据引用），下次 Planner 调用按最近优先提供，总序列化长度不超过 3,000 字符，计入原上下文预算。它们是可修正的历史判断，新观察改变适用条件时仍可重新考虑旧思路。摘要不重复注入 Solver 面板，旧摘要的证据编号也不会自动获得本次证据引用资格。`events.jsonl` 的 `route_selected`、`route_switched` 保存完整前后路线与差异说明供审计。

**Monitor** 在连续错误、最近 12 个动作中同一动作达到阈值，或距离上次审查已有 12 个观察时介入。动作比较保留完整命令，忽略描述与超时参数；输出时间或随机数变化不再掩盖重复。默认三次重复触发审查，同一命令在最近 12 次执行中已有六次时，执行入口拒绝继续原样重跑，允许改做其他检查。审查不强制把有效重复判成失败。

固定三次恢复、两次验收上限已移除。辅助调用仍有策略配额；配额用尽时 Solver 可继续执行，完成验收无法获得有效判断时以 unverified 结束。所有角色仍共享费用、请求、工具和时限硬上限，未知计费不重放。Critic 保留原始任务及成功执行证据约束，同一证据状态不重复验收；任务级验收覆盖质量仍需要后续验证。

辅助角色采用小型 JSON 输出协议，限制输出长度和总调用次数。辅助调用不带整个 Solver 历史。原文回读会进入辅助角色可见上下文，避免 Solver 看过、Critic 却无法核验。上游 DSH 的 TokenMeter、工具历史裁剪和上下文压缩负责长会话；其模型调用也进入统一账本。

运行器可用 `limits.auxiliaryMaxOutputTokens` 覆盖辅助角色的输出额度（仍受 `maxOutputTokens` 上限约束并计入统一预算），以适应带思考输出的模型。未配置时沿用角色默认额度；该参数不产生额外请求。

这些措施具有可验证的结构效果。真实 Token、费用和成功率改善仍需同题、同模型、同预算的实测，字符压缩比例不能替代该结论。

## 自进化

策略是经过严格校验的 JSON 工件，身份取规范化内容 SHA256。可改变：四个推理角色的指导文本、滤网字符预算、近期证据数量、上下文上限、停滞阈值、辅助调用配额，以及 `initial/stalled/finish` 三种事件下的角色顺序。每条路径最多三个不重复角色，初始 Planner 和最终 Critic 必须存在。任务、工具权限、官方评分和外部资源预算始终由运行器控制。

`src/evolution.mjs` 的 `evolve()` 完成提案、父子交错评价、选择与冻结发布。宿主提供已完成训练记录、验证题目，以及两个回调：

```js
import { evolve } from './src/evolution.mjs';
await evolve({
  parent, training, validation, testIds, out,
  limits: {maxTokens: 1000000, maxCost: 100},
  propose, // ({parent, experience, budget, requestId}) -> {policy,hypothesis,usage}
  evaluate // ({taskId,split,policy,conditionsId,budget,requestId}) -> Trial
});
```

宿主应使用固定模型、环境、种子和预算生成 `conditionsId`，每次评价创建独立环境、调用 `runTask()`、运行官方评分并 finally 清理。回调必须在整个运行期间执行传入的剩余预算，返回全角色已结算费用。THLD 校验错题、错候选、划分重叠、未激活、未知用量、缺少评分或清理回执，拒绝这些记录进入选择。

Trial 必需字段为 `runId/taskId/split/policyId/conditionsId/score/officialSuccess/complete/cleaned/activated/status/usage`；score 范围 0–1，officialSuccess 单独记录官方全项通过，usage 包含 `inputTokens/outputTokens/cost`。功能分满分可能仍有回归项失败，两种指标分别比较。训练记录可附有界 `evidence`。DSH 账本的缓存输入与普通输入分列，转换 Trial 时两者都必须计入 inputTokens；费用使用同一供应商计价单位，不能由 Token 数擅自伪造结算金额。

质量和完整成功数不得下降，工程错误不得增加。纯效率晋升还要求候选无工程错误、Token 更少且费用不增加，防止通过提前失败“省钱”。更高质量可以接受增加的成本，必须在报告中同时展示。

每次外部调用前保存 requestId 和 intent。异常中断后保留 `inflight`，重启不会重发未知请求；提供原请求的 `recovery:{requestId,result}` 才能继续。完成轮次重复加载不再派发，`selected.json` 冻结保存。硬杀进程留下的学习锁需要核验原协调器已退出后处理。`examples/learning.mjs` 展示了完整回调契约；其中评分和 Token 为显式合成数据，仅用于工程演示。

## 文件与上游复用

| 文件 | 职责 |
|---|---|
| `src/filter.mjs` | 原文存档、筛选、去重、分页 |
| `src/core.mjs` | 角色状态、条件调度、证据核验 |
| `src/policy.mjs` | 策略校验与身份 |
| `src/dsh.mjs` | 官方 DSH 服务组合、插件、共享调用账本 |
| `src/evolution.mjs` | 学习、配对选择、恢复与发布 |
| `src/cli.mjs` | 命令行入口 |

通用基础设施来自 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)，MIT，固定 DSH `0.2.0-rc.2`。直接使用 Cordis、AgentLoop、Sessions、Tools、LLM pi-ai 适配器、原生 shell、TokenMeter 与 Compaction 包；没有私有 Solver 循环或自制模型 HTTP 客户端。完整安装和传递依赖见锁文件。

结果目录记录 `run.json/result.json/events.jsonl/requests.jsonl`、DSH 原生会话和完整原文证据。Critic 的程序检查约束真实证据引用和执行状态，任务的语义覆盖仍由模型判断，官方成功由外部评分给出。当前工程验收使用零模型测试及原生 DSH 集成；尚未启动新的付费训练或 LongCLI 正式评测。

2026-11-25 验收：45 项测试全部通过，无跳过。包括完整角色链、实际 PowerShell、仅本机 HTTP 假端点的官方 pi-ai 适配器、原生上下文压缩计费、未知请求保留、证据回读、父子选择与恢复。原始回执为 `verification/tests.tap`。CLI 学习演示 `runs/cli-learning-final` 连续运行两次，第二次没有重新评价。HTTP 测试需要操作系统允许访问 127.0.0.1；在禁网络的沙箱里需允许本机测试网络。

2026-11-26：全量 TB2 对照使用 `experiments/tb2-full89-matched/CONFIG.txt`，89 题全部独立重跑，临时高 Token 批次单独保留。`runTask()` 新增可选的 `maxTools`、`maxCostMicroCny`、`inputCeilingTokens`；`maxTokens:null` 明确关闭累计 Token 上限。费用模式沿用历史 HLD 的峰值估算和整上下文预留，所有角色共享账本，未知请求保留预留并停止后续调用。`model.temperature` 和 `model.thinking` 经原生请求配置生效，原始配置及逐请求实际参数均落盘。最终本地 61 项测试、服务器打包环境 13 项集成测试通过，包含本机真实 Anthropic 请求体检查，全程零外部模型调用。


2026-11-30 本地修复：新增 v2 候选路线、重复动作与历史测速命令回归；未更新冻结实验包，未部署或恢复 TB2，未执行付费模型调用。自进化仍需独立授权的训练/验证阶段，本次没有生成或宣称学得策略。
