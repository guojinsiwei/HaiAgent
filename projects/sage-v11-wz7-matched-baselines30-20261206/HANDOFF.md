# WZ7 实验交接 · SAGE v4、VLAAGUI、SAGE v11

## 实验与当前进度

要回答的问题是 v11 在同一批 OSWorld Verified 任务上相对冻结的 v4 和 VLAAGUI 有无改善。v11 已完成。v4 与 VLAAGUI 各自按同一份原始 30 题文件和同一顺序运行，每组最多 5 个执行位。题单文件 SHA-256 为 `917ac3a36abaf104b3eab48751235940e24a00f8b7f2d9f66f3e8dfea41214b6`。共同环境为 WZ7 原生 OSWorld、seed 0、官方任务评价、GLM-5.3-Flash low、50 个 GUI 动作、150 次项目模型请求和 7,200 秒。v4 使用与 v11 相同的冻结五角色图 `c74de777`，保留 SAGE 的辅助格式修复。VLAAGUI 保留原生反思、门控和各自的输出上限，运输层接入共同计费。

北京时间 2026-12-06 22:22:55 快照如下。

| 方法 | 官方评分 | 满分 | 执行中 | 待派发 | 工程缺分 |
| --- | ---: | ---: | ---: | ---: | ---: |
| v11 | 30 | 16 | 0 | 0 | 0 |
| v4 | 15 | 10 | 5 | 10 | 0 |
| VLAAGUI | 9 | 8 | 5 | 11 | 5 |

v11 的最终均分为 0.5646027。本轮两组共用新增 30,000,000 Token。快照时新账本已结算 8,881,597 Token、在途预留 6,786,432 Token、未知费用 0。共享旧账本和预留仍在原处。上表是进度统计，结论以逐题合并报告为准。

## 服务器与查看方式

使用已有授权登录 WZ7（`172.16.156.27`）。实验目录和读取命令如下。

```sh
cd /data/share/lizh639/sage-v11-wz7-matched-baselines30-20261206
cat status.json account.json
cat scoring-recovery/completed.json
cat FINAL-COMPARISON.json
```

两份完成文件会在相应阶段结束后产生。原批次运行过程中，可用下面的只读命令按需导出当前已评分题的配对结果。

```sh
/data/share/lizh639/sage-3.0.3-zhb186-20261120/.venv/bin/python -B compare_recovered.py
```

主协调器在 `LAUNCHED.json` 登记，交接时验证为 PID `1215374`、Linux start ticks `7021212`。评分修复协调器在 `scoring-recovery-launch.json` 登记，交接时验证为 PID `1246019`、start ticks `7064365`。PID 可能被复用，定位时核对 start ticks 和命令行。协调器日志分别为 `coordinator.log` 和 `scoring-recovery-coordinator.log`。原始实验的逐题产物在 `v4/test/<task-id>/attempt-001/` 和 `vlaa_gui/test/<task-id>/attempt-001/`。同题 v11 成绩已从 `/data/share/lizh639/sage-v11-wz7-holdout30-20261206-no-drive` 按题目与官方成绩哈希验真后写入 `v11-scores.json`。

## 维护重点

当前两组会自动补位。评分修复协调器已启动并等待同一把 `dispatch.lock`，原批次完整退出后才读取缺分记录。无需再启动部署脚本或补测脚本。每次补测继续走原共享账本，最多 5 并发。若出现 `HOLD.json` 或未知费用，依据同题计费流水和容器清理回执排查，保留未知费用预留。

初版 VLAAGUI 外层终态守卫会在部分无效 GUI 提案上提前抛出异常。对原生入口明确允许继续官方评分的模型拒绝，补测会把终止结果交回原生入口评分。自动补测只接收这类异常、首轮全部请求有回复且容器已验证清理的任务，结果单独写入 `attempt-002`。交接时符合该错误类型的是 VLAAGUI 的零基题号 2、4、5。题号 0、7 是终态契约多次拒绝后的提前退出，目前不匹配自动补测条件，报告保留缺分。后续诊断以各题的 `failure.json`、`result.json`、`events.jsonl` 和 `terminal-contract-rejections.jsonl` 为准。

原批次报告 `COMPARISON.json` 会在首轮停止派发并退出后生成。以评分修复后的 `FINAL-COMPARISON.json` 为准，查看 `pairs.v4` 和 `pairs.vlaa_gui` 的共同正式评分题数、满分数、均分和独赢数。仍缺分时标明缺失题与可比题数。两组均有 30 道正式成绩时，可以直接报告完整的同题结论。
