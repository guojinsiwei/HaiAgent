# Delta2 · v2 + v8p

本版本作为贡献一「上下文感知的语义探索」的固定基准。DSH 插件入口为 [src/plugin.mjs](src/plugin.mjs)。运行时以 2026 年 12 月 14 日 v8p 的固定组为参照，沿用 v2 的复核时机。它可作为后续训练的第 0 代。训练器和其他候选策略保留在原项目中。

## 一次探索如何推进

1. 将终端回执、任务约束、工作区状态和检查结果组织成结构化上下文。新内容增量传递，历史输出按需读取。
2. Planner 用协议 3 提出候选路线、评价适用性，明确进展信号与放弃条件。Solver 使用原生工具执行。当前路线被否定或连续遇到相同失败时提前复核；命中进展条件时可推迟周期复核。复核允许保留原路，也允许换路。
3. 不启用独立 Monitor。提交时保留 Critic、后台任务进展确认及异常回执处理。仍在推进的同一后台任务可以等待，失去可验证进度后回到原验收流程。

## 使用

使用 Node.js 24.4 或更高版本及 DSH 0.2.0-rc.2 宿主。插件与宿主共享 DSH 依赖。注册前由宿主装好 LLM、系统提示和原生工具服务。

```js
import * as delta from './src/plugin.mjs';

await ctx.plugin(delta, {
  workspace: '/work/task',
  auditDir: '/logs/delta2/task-01',
  taskInstructionPath: 'TASK.md'
});
```

任务目录与日志目录要分开。公开题面相对路径可省略。更换版本时使用新会话和日志目录，防止跨版本恢复。插件在日志与检查点的 reviewTimingPin 中记录源码、策略、角色开关和协议。可通过 DELTA2_TASK_ID 与 DELTA2_VALIDATION_ID 关联题目和研究登记。

固定配置默认启用语义探索、Planner、Critic，关闭 Monitor。初始观察步数为 3，常规路线窗口为 12，停滞阈值为 3。策略文件 [profiles/incumbent.json](profiles/incumbent.json) 供校验，加载插件无需传入。version 为 8 表示运行时策略格式，空规则表沿用 v2 的动作。指定其他策略、工作流、组别或旧 Planner 协议会报错。原始 v2、v8p 与本版的源码身份各自独立。

默认请求上限 400，工具上限 600，任务计时 7200 秒。宿主在实际求解开始时创建会话。复现历史 TB2 的 Bash 回执与 50 元估算上限时，将 [profiles/tb2-gpt.json](profiles/tb2-gpt.json) 的内容合入上述插件选项。该文件使用当时的 RelayCore gpt-6.2-sol 估价参数，仅用于确认支持原生 Bash 的对应宿主。默认未设置模型价格，未开启 Bash 管道回执。真实请求的线路、模型、费用和逐请求版本追踪由实验宿主负责。归档不含密钥、宿主依赖或镜像。

## 验证

在项目目录运行 `npm test` 执行 11 项离线测试。具备完整 DSH 与 Cordis 依赖的宿主还可运行 `npm run test:host`，验证安装、检查点恢复和配置冲突。两类测试均无需模型调用。

归档内 [verification/results.json](verification/results.json) 记录与原固定组的历史对照。501 个历史回读决策点与 156 个常规窗口的动作全部一致。FastText 回放包含原版 2 个和本版 7 个提交回调，另有 8 个反例。验证覆盖决策与恢复逻辑，未测整题成功率或 Token 收益。

原工作区的复核入口为 `node experiment_records/delta2-v2-v8p-20261214/verify.mjs`，依赖同一工作区内的原始历史档案。复核仅读取历史记录，不执行轨迹中的命令。
