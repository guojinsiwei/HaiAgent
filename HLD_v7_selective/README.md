# HLD V7 Selective

面向终端任务的 HLD V7 候选版。源码基于 2026 年 12 月 3 日的 `5a5e39bf5cfe`，冻结 V7 对照为 `7dbb64bfec26`。发布源码的完整 SHA-256 为 `d6bb49b50714b5e9c5f8772406f08f9e426f4cae2d7c22ed66f14ce366b7ce56`。[源码清单](verification/source-lock.json)

求解阶段将可复现的重复诊断与语义路线关联，保留显式重试，同时允许低分重复备选让位给有效的首选路线。提交阶段将多种有回执支持的解释返回给求解器，并保留未解决义务。检查脚本、权限故障和每项要求对应的证据分别核验。比较采用父版原有的求解预算。[轨迹审计与逐题比较](verification/trajectory-audit.md)

## 离线验收

在当前工作区安装好的 DSH 依赖和 Node 24 或以上版本中，从本目录执行下列命令。Linux 原生检查需要可用的进程隔离后端，Windows 测试需要 Git Bash 在进程搜索路径中。

```sh
npm test
```

在本次验收环境中，Windows 和 Linux 两端各通过 53 项测试，包含真实 DSH 插件入口、文件保护、重复调用与提交边界。固定历史输入的三种回放分别记录在 [工具回执](verification/solver-replay.json)、[规划回复](verification/planner-replay.json) 和 [提交歧义](verification/interpretation-replay.json)。这些数字衡量规则行为，实际成功率和 Token 消耗使用新配对批次的官方成绩与供应商用量核算。

## 新八题配对实验

本批题目避开近期 19 个批次的 25 道题，覆盖终端、数值优化、模型恢复、图像棋局、证书、数据库、日志和多语言编程。每题在两个独立工作区里各运行一次，使用冻结 V7 和本候选版，沿用同一官方任务修订、评分器和依赖。原全量 V7 在十月接触过这八题，本次比较以同期重跑为准。[官方题目、缓存与历史来源](verification/tb2-new8-selection.json)

在 236 使用同一 deepseek-flash 接口，温度 0，关闭 thinking。每题每版最多 400 次模型调用、600 次工具调用、7,200 秒、20 元，经同一分任务账本计量。总并发 8，每臂最多 4 个执行位，整个批次 16 次，上限 320 元。只读进度可从工作区根目录用下列参数查询。

```sh
python HLD_v7_recovery/verification/tb2-revision-diagnostic.py --selective-paired-eight --status
```
