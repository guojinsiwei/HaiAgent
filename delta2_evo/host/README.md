# DSH 单题接入

每个训练任务使用独立 DSH 进程和干净沙箱。宿主预装 DSH 0.2.0-rc.2 的 LLM、SystemPrompt、原生工具和安全隔离服务。这里复用同版本的 `@deepseek-ai/dsh-llm-pi-ai` 及 `@earendil-works/pi-ai` 0.87.1。原容器中已有的 relaycore-gpt 适配器、旧 Delta 插件与全局 fetch 补丁应移除，防止重复注册或结算。

外层按 `evolution/study.mjs` 的 job 设置 `DELTA2_TASK_ID=job.task`、`DELTA2_VALIDATION_ID=job.experiment` 和 `HLD_PLANNER_PROTOCOL=3`。AppWorld 设 `KZ_APPWORLD=1`，挂载既有 world 服务的 health 和 review-mode 接口。SWE-Gym 在独立仓库沙箱内运行。使用已验证的 POSIX Bash，保持历史回执配置。

```js
import {installSolver} from './host/solver.mjs';
const route = await installSolver(ctx, {
  job, workspace, taskInstructionPath, directory, evoPolicy,
  key, budget, ingress, proxy
});
```

三个绝对路径分别是工作区 `workspace`、已创建且未使用的单次日志目录 `directory` 和只读策略文件 `evoPolicy`。后两者放在工作区外。策略文件仅保存 job.policy，包含第零代空规则。公开题面 `taskInstructionPath` 使用工作区内的相对路径。

宿主以返回的 route 作为默认模型启动一条原生 DSH 会话，传入公开题面并运行到终止，最终释放 ctx.fiber。此函数只安装插件。外层负责环境准备、原生求解循环、7200 秒硬超时、物理请求预算、官方验收及清理。密钥和代理仅由受信进程持有，避免导出到工具环境。budget、ingress、proxy 遵循 [传输接口](../infra/responses.mjs)，缺少证实时拒绝请求。示例中的测试桩限离线使用。

DSH 写入 `directory/kz`，模型请求、版本和用量写入同一尝试目录的传输日志。外层将官方结果和环境回执写为 official.json、run.json，由 [collect](../evolution/receipts.mjs) 核验。工程中断保留原尝试的费用与日志，重跑新建目录。

在工作区根目录执行下列测试。它通过真实 DSH、PI SDK、内存响应流以及临时评分样例验证两种任务接入和记录核验，不访问模型或正式评测环境。

```powershell
node --no-warnings --loader ./HLD_cli/scripts/offline-dependency-loader.mjs --test delta2_evo/host/solver.test.mjs
```
