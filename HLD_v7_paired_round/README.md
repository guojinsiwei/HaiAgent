# HLD V7 Paired Round

这是面向终端任务的 HLD 迭代版。DSH 运行模型和原生工具，HLD 负责组织终端证据、选择语义路线，并在交付时复核公开要求。软件包版本为 `0.2.0`。本轮 TB2 使用的求解器源码指纹为 `2e239b61afd303a734ebfe26da5e41ba9d73085830085beccce7a3d165cf197a`，直接母版为 `6c3b426a130b`。

## 快速开始

使用 Node.js 24 或更高版本。在项目根目录安装锁定的依赖并运行离线测试。

```sh
npm ci
npm test
```

将公开题面保存到任务工作目录的 `task.md`。以下示例在该目录运行，审计日志放在另一个目录。把两个示例路径替换为实际路径。

```sh
npm start -- --workspace ./my-task --audit-dir ./my-audit --task-file task.md --check
npm start -- --workspace ./my-task --audit-dir ./my-audit --task-file task.md
```

第一条命令核验 DSH 配置，第二条执行任务。运行真实模型需要为当前终端配置供应商凭据；使用原生 DeepSeek 路由时由 DSH 读取 `DEEPSEEK_API_KEY`。已有兼容路由配置可通过 `--route-patch <文件>` 传入。完整参数见 `npm start -- --help`。作为 DSH 插件接入已有项目时，模块入口是 `src/plugin.mjs`。

## 从母版改了什么

**交付跟踪。** Solver、Planner 和提交复核共用同一份公开交付清单。原题要求把查询写入 `/app/solution.sparql` 时，从解题第一步起就跟踪这个文件。进入原有预算收敛阶段时，确认缺失的文件会出现在交付提示中。输入、示例、禁止写入的文件以及状态未知的路径各自保留原意。文件存在后仍须验证内容。

**重复检查。** 提交复核后，工作区没有变化、同一个前台检查已成功执行六次，下一次相同调用会先返回这六个回执。Solver 可以检查现有回执、改测另一个条件，或有意重复调用以获得新观测。对在临时目录重新编号的 Python 探针，另行比对脚本正文、执行参数、输出切片和实测输出哈希。这些提醒不会替 Solver 提交，也不把任务标记为成功。

## 如何核对

`npm test` 在独立目录里核验源码指纹、交付目标绑定和归档探针回放，不需要凭据。保留整个历史工作区的开发者还可运行 `npm run test:workspace`，在同一个候选插件上执行母版回归。正式 TB2 实验使用服务器上的 DSH 容器、预算网关和官方评分器，每题上限为 400 次模型调用、600 次工具调用、两小时和 20 元。

旧版八题轨迹逐题列出了官方分数、用户中停的试次和触发本次修改的证据。新一轮单独记录，比较时应在相同题目上计算，缓存读取计入已知 Token。[旧版审计](verification/eight-retry-audit.md) · [本轮启动记录](verification/eight-launch.json) · [候选源码锁](verification/source-lock.json)
