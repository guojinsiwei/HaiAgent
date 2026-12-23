# 2026-12-17 五基准续跑与 R12 迁移验证

surf3 的实验目录为 `/mnt/data3/surf3/delta-five-20261217`。旧执行器在 `core`，接续执行器在 `extension`，调度脚本在 `repair`。新进度的唯一入口是 `extension/progress.json`。原始控制器的 `HOLD` 是交接凭据，标记由 `transition.py` 在所有原 worker 进入运行后创建。旧进度文件里的 waiting 已转交新队列，切勿重新派发。保留标记、原始失败文件和四笔未结算请求。

## 只读检查

在 surf3 执行以下命令。汇总从 `extension/experiment.json` 读取已注册的 108 条任务，跨原目录和接续目录按实际工单编号确认身份。原 4 条中断已单独归档在 replacements，不进入成绩。新补跑启动后可以在 `extension/runs` 中核对 assignment、parent/job.json 与 parent/audit 下的逐请求回执。

```sh
cd /mnt/data3/surf3/delta-five-20261217/extension
PYTHONPATH=.:ops:finish:..:../repair venv/bin/python -B ../repair/report_transfer.py --all
tail -n 12 logs/bridge.log
```

## 对照与配置

本轮复用原始 13 条已出结果或仍在执行的非 AppWorld 工单，接续原先未启动的 43 条，增加 4 条全新补跑及 48 条独立 R12 工单。原五基准对照共 30 对，迁移对照使用其中 LongCLI、TB2.1、SWE-Verified、SWE-Pro 各 6 道，共 24 道。各题四组包含冻结 Delta、普通自进化 R11、语义匹配 R12、语义匹配加收益反馈校正 R12。AppWorld 仅保留前两组。两个 R12 模型均冻结，不进行目标基准训练。进化只使用历史训练分区。

沿用原版 gpt-6.1-terra low，使用固定 api-cn.relaycore.cn 节点，经双源核验为英国伦敦，禁用回退。共享上限 8 个 worker 和 4 个请求位。旧控制器上每个任务最多占一个模型槽，交接阶段按旧任务数保守预留，最多预留 4 个。新队列在首次有可用槽时补位。SWE-Pro 限时 50 分钟，其他基准 120 分钟，排队时间不计入。单题 400 请求、600 次工具、50 元预算。每次试验使用独立沙箱和计数。物理请求账本保留请求模型与服务端披露的身份、角色、时间和重试。未宣告版本或指纹时不另行推断。

## 四条 AppWorld 中断

| 题目 | 组别 | 出错请求 | 直接原因 |
|---|---|---:|---|
| b6d1104_1 | Delta | 36 | server_error，上游过载 |
| b6d1104_1 | R11 | 74 | invalid_prompt，内容策略拒绝 |
| 042a9fc_3 | Delta | 44 | 上下文压缩请求等待约 911 秒后返回 upstream_error |
| 042a9fc_3 | R11 | 70 | HTTP 502 |

四条原请求均未交付结果，服务端没有提供可对账用量。升级后的 AppWorld 传输层记录原始故障类别和请求标识，故障后对后续独立请求退避并探测固定节点。只有已结算、未交付输出且符合原协议约束的暂时故障才允许有限重试。对缺失用量和内容拒绝不自动重发。旧分支不续接，补跑在原始任务初态创建新实验 ID。新故障单独报告。只用环境一致且双方或四方均有官方分的任务比较成功率和 Token。
