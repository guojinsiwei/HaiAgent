# T-HLD 0.5 全轮根因核查与 0.5.1 修复

2026-12-01。本轮 30 题全部结束，两个队列 active/pending 均为空，本次没有新增模型请求或恢复队列。

29 题取得官方评分，T-HLD 成功 9/29（31.0%），同题 HLD 成功 15/29（51.7%），下降 20.7 个百分点。T-HLD 已结算总 Token 为 632,726,093，HLD 已记录总 Token 为 364,386,429，已知用量增加 73.6%。Token 口径均包含输入、输出、缓存读取及写入。T-HLD 另有两次用量未知，HLD 历史账本有 13 次用量未知；上述比例只比较已知用量，不能视为完整账单比例。T-HLD 未知请求预留原样保留，计入预留的 accountedTokens 为 634,555,163，不将预留当作已消费。第 30 题 mteb-leaderboard 在镜像准备阶段失败，零模型，未计入同题 29 题比较。

核查覆盖全部 29 条新模型轨迹、6,527 条工具回执，以及 30 条配对 HLD 原始轨迹、16,390 条原始事件。cohort.json 保存角色调用、压缩事务和评分输出；deep-new/deep-hld 保存源日志与 SHA；comparison.json 由 report.py 生成。命令重复统计使用工具名、原始命令和工作目录的精确身份，不根据描述文字合并。本报告没有把离线字符缩减当作实际 Token 节省。

## 已确认的主要浪费

全部压缩请求 1,431 次，其中 1,360 次事务报错；压缩请求已结算 198,611,831 Token，占总量 31.4%。schemelike-metacircular-eval 的 246 次压缩全部因输出上限截断失败，零有效提交，却反复携带不断增长的历史发起摘要。原配置只给摘要 2,048 输出额度，失败被上游记录后，下个求解步骤重新触发，没有有效退避。失败还会增加后续 Solver 携带的历史费用，因此不能仅用摘要本身 Token 估算全部损失。

portfolio-optimization 同一数值探针重复 576 次。此前控制器的换路提醒已真实送入 Solver，Solver 仍继续原命令。单靠提示和辅助角色无法保证换路落地。tune-mjcf 也有 119 次相同错误检查；辅助规划已经指出目标 API 使用错误，求解器仍反复访问旧属性。增加额度会继续放大这种失控。

## 当前修复及验证边界

0.5.1 将压缩输出调至 8,192；已结算的截断摘要通过本地摘录检查点兜底，原失败请求仍照常计费。其他压缩失败按 8/16/32 步退避，保留 Solver 求解机会；未知模型费用仍阻止后续请求，不重放。压缩事务、工具配对与不可变历史继续由 DSH 管理。

重复探针达到六次后申请本地上下文恢复，同一簇后续每 32 次可再次恢复；本地检查点带入原任务、最新路线、未完成要求和近期不同观察，改变当前工作上下文。工具继续可用，保持预算、任务时限、未知请求规则，不使用启发式早停。恢复是否提交单独写 recovery.jsonl，失败不能记录为成功。恢复测试使用固定适配器，只证明原生上下文事务提交、任务继续和零额外摘要调用，尚不能证明真实模型会执行正确路线。

真实 DSH 循环新增了截断摘要回退与停滞恢复回归测试。完整本地验证见 verification/offline.json。真实成功率与端到端 Token 改善仍待新的官方配对实验，当前没有改善幅度结论。

## 仍需区分的失败

headless-terminal 为 6/7 检查通过，后台命令检查连接 localhost:8000 被拒；自测遗漏异步后台行为。hf-model-inference 在解题阶段接口调用成功，评分阶段 localhost:5000 已拒绝连接；必须核验进程处置和评分生命周期，当前未声称服务保活问题修好。验收建议已增加异步返回后的行为和服务存活检查，提示改动本身不能保证通过。

pytorch-model-cli 为 5/6 检查通过，最后一项卡在评分器下载 MNIST 的 TLS EOF/404。它是实际官方 0 分，但不能据此断言模型实现退化。mteb-leaderboard 是镜像源不可用。上述环境问题未通过修改标准答案或评分断言掩盖，也未付费自动重跑。

其他性能、数值、协议实现错误仍需要官方评分验证。本轮结果足以否定“已经优化成功”的判断；离线通过不能替代修复后的真实效果。

## 逐题账目

| 任务 | T-HLD/HLD 官方成绩 | T-HLD 已结算 Token | HLD Token | T-HLD 终态 | 最多相同命令 | 压缩错误/请求 |
|---|---:|---:|---:|---|---:|---:|
| build-cython-ext | 1/1 | 1,735,612 | 15,830,067 | submitted | 2 | 0/0 |
| code-from-image | 0/1 | 23,767,280 | 8,564,167 | tool_budget_exhausted | 18 | 0/6 |
| count-dataset-tokens | 1/1 | 1,037,387 | 7,693,065 | submitted | 4 | 0/0 |
| extract-moves-from-video | 0/0 | 60,901,756 | 2,848,378 | cost_exhausted | 9 | 180/183 |
| headless-terminal | 0/1 | 521,149 | 14,137,329 | submitted | 2 | 0/0 |
| largest-eigenval | 0/1 | 31,634,804 | 15,873,330 | engineering_failure | 246 | 90/92 |
| password-recovery | 1/1 | 319,055 | 7,181,241 | submitted | 1 | 0/0 |
| portfolio-optimization | 0/1 | 25,571,404 | 6,303,082 | tool_budget_exhausted | 576 | 0/8 |
| protein-assembly | 0/0 | 72,966,297 | 29,207,475 | cost_exhausted | 4 | 193/195 |
| pytorch-model-recovery | 1/1 | 194,887 | 16,151,420 | submitted | 4 | 0/0 |
| qemu-alpine-ssh | 0/0 | 323,767 | 14,995,084 | submitted | 1 | 0/0 |
| raman-fitting | 0/0 | 70,976,242 | 7,896,954 | cost_exhausted | 1 | 224/226 |
| regex-chess | 0/0 | 25,051,993 | 15,192,240 | tool_budget_exhausted | 580 | 0/6 |
| torch-pipeline-parallelism | 0/0 | 952,292 | 26,089,188 | submitted | 2 | 0/0 |
| tune-mjcf | 0/1 | 21,177,530 | 8,021,609 | engineering_failure | 119 | 69/70 |
| chess-best-move | 1/0 | 3,266,922 | 14,973,489 | submitted | 2 | 0/1 |
| dna-assembly | 0/0 | 25,901,402 | 14,476,870 | tool_budget_exhausted | 502 | 1/10 |
| extract-elf | 1/0 | 70,098 | 9,535,280 | submitted | 1 | 0/0 |
| git-leak-recovery | 1/1 | 66,346 | 2,014,560 | submitted | 1 | 0/0 |
| hf-model-inference | 0/0 | 550,766 | 9,843,106 | submitted | 4 | 0/0 |
| log-summary-date-ranges | 1/1 | 101,422 | 5,008,810 | submitted | 1 | 0/0 |
| make-mips-interpreter | 0/0 | 41,824,781 | 937,986 | cost_exhausted | 43 | 162/163 |
| model-extraction-relu-logits | 0/1 | 25,531,770 | 20,831,371 | tool_budget_exhausted | 324 | 0/7 |
| mteb-leaderboard | 无评分/0 | 0 | 8,403,972 | environment_failure | 0 | 0/0 |
| path-tracing | 0/0 | 26,835,790 | 16,581,841 | tool_budget_exhausted | 1 | 1/11 |
| pytorch-model-cli | 0/1 | 741,430 | 7,306,614 | submitted | 1 | 0/0 |
| rstan-to-pystan | 1/1 | 424,759 | 16,484,447 | submitted | 1 | 0/0 |
| sam-cell-seg | 0/0 | 54,418,103 | 20,956,750 | cost_exhausted | 105 | 165/168 |
| schemelike-metacircular-eval | 0/1 | 85,897,297 | 16,720,935 | cost_exhausted | 2 | 246/246 |
| video-processing | 0/0 | 29,963,752 | 12,729,741 | tool_budget_exhausted | 100 | 29/39 |
