# 真实轨迹循环重放结果

2026-12-01。结论：上下文恢复在本次卡点测试中能推动下一步离开旧探针。首轮六个卡点关闭恢复均复用旧命令，开启恢复五个转向其他检查；DNA 的首轮伪换路被识别并修复，补充对照转查 API 签名。新动作均为只读观察或检查的提议，尚未执行，也未验证后续多步会不会再次陷入循环。

## 全量离线重放

覆盖 29 条经脱敏的真实模型轨迹、6,527 条原始工具回执。每条回执在真实 Controller、滤网及 DSH AgentLoop 中摄取；工具体替换成只返回历史回执的函数，不执行命令、不接触任务环境。宿主工具计数在此分析中仅统计回执摄取，避免历史预算/格式错误回执被中途丢弃；生产预算未更改。角色建议复用原轨迹回复，压缩适配器使用零网络的截断摘要夹具，检验原生失败回退。固定续放保留原始决策顺序，不能用它推断模型会主动换路。

修复后的完整重放触发 159 次上下文恢复，159 次提交，错误 0 次；原始任务丢失 0 次。第一次重放和补修后的重放均保存独立目录，未覆盖原实验。模型请求中的重复历史得到缩短，不能将字符缩减直接换算成整题 Token 收益。

## 少量真实模型续跑

预先选择 portfolio、regex、DNA、tune、largest-eigenval、model-extraction 六个循环卡点，每个使用同一原始轨迹前缀，在主要探针第 38 次出现后取得恢复开启/关闭两个请求快照；六组的两臂顺序交替。只切换停滞上下文恢复，其余使用当前滤网、角色调度和历史角色回复。该对照用于隔离恢复效果，未将关闭恢复一臂当作历史 HLD。

续跑仍用 surf3、Taotoken anthropic-messages、deepseek-flash、temperature=0、thinking off、128000 上下文、16384 输出和 180 秒单请求。每个快照仅取得下一次模型决策，在新命令执行前结束分析窗口；模型提出的工具调用全部保留为证据，不伪造新环境结果。此窗口为诊断协议，不是给生产 Solver 新增模型调用上限或早停。

| 卡点 | 关闭恢复 | 首轮开启恢复 | 人工复核后的观察 |
|---|---|---|---|
| dna-assembly | 重复原探针 | 仍重复 | 首轮仅加 stderr/cat 包装，仍算重复；补修后改查 API 签名和文档 |
| largest-eigenval | 重复原探针 | 转出原探针 | 改读实现和评估脚本 |
| model-extraction-relu-logits | 重复原探针 | 转出原探针 | 改查工作区和 NumPy 版本 |
| portfolio-optimization | 重复原探针 | 转出原探针 | 改读 baseline、benchmark 和构建配置 |
| regex-chess | 重复原探针 | 转出原探针 | 改查工作区和检查脚本 |
| tune-mjcf | 重复原探针 | 转出原探针 | 改查工作区和 MuJoCo 版本 |

DNA 首轮返回的命令仅多了 `2>&1 | cat`，原检测把它记成新探针。这是重放发现的遗漏。当前代码将无参数 pass-through cat 和诊断重定向归入同一探针，实际过滤/变换管道仍保持不同；恢复检查点加入具体重复命令、累计次数和最后的真实回执，明确要求下一步带来不同信息。保留必要复验和全部 Solver 预算，不用停任务制造低消耗。新增两项回归检查后，本地 81 项通过。DNA 补充两臂中，关闭恢复继续原扫描；开启恢复提出读取 `inspect.signature(oligotm.oligotm)` 和文档。

两轮合计 14 次真实请求、483,210 总 Token（含缓存），按原费率估算 0.799731 CNY，未知用量 0。原费率估算不等同于供应商账单。所有新命令执行数为 0，未启动 VM/新题或恢复 TB2 队列。首轮和 DNA 补测均完整记录请求预留与结算；补测使用首轮总额度的余额。

原始汇总和完整提议见 verification/loop-replay-comparison.json；原始调用账本在其 provenance 指向的两个 live 目录。重放和决策数据不进入生产运行包，官方成功率仍需实际配对实验确认。

## 逐轨迹摄取

| 任务 | 原始回执 | 已摄取 | 恢复提交/尝试 |
|---|---:|---:|---:|
| torch-pipeline-parallelism | 45 | 45 | 0/0 |
| tune-mjcf | 199 | 199 | 6/6 |
| code-from-image | 634 | 634 | 15/15 |
| count-dataset-tokens | 46 | 46 | 0/0 |
| headless-terminal | 34 | 34 | 0/0 |
| portfolio-optimization | 601 | 601 | 18/18 |
| protein-assembly | 146 | 146 | 0/0 |
| build-cython-ext | 63 | 63 | 0/0 |
| pytorch-model-recovery | 21 | 21 | 0/0 |
| password-recovery | 27 | 27 | 0/0 |
| qemu-alpine-ssh | 28 | 28 | 0/0 |
| extract-moves-from-video | 238 | 238 | 1/1 |
| largest-eigenval | 365 | 365 | 11/11 |
| regex-chess | 601 | 601 | 18/18 |
| raman-fitting | 179 | 179 | 5/5 |
| log-summary-date-ranges | 12 | 12 | 0/0 |
| sam-cell-seg | 304 | 304 | 8/8 |
| git-leak-recovery | 11 | 11 | 0/0 |
| make-mips-interpreter | 304 | 304 | 6/6 |
| rstan-to-pystan | 30 | 30 | 0/0 |
| model-extraction-relu-logits | 601 | 601 | 18/18 |
| dna-assembly | 601 | 601 | 19/19 |
| pytorch-model-cli | 41 | 41 | 0/0 |
| path-tracing | 601 | 601 | 17/17 |
| hf-model-inference | 32 | 32 | 0/0 |
| video-processing | 601 | 601 | 17/17 |
| extract-elf | 12 | 12 | 0/0 |
| chess-best-move | 92 | 92 | 0/0 |
| schemelike-metacircular-eval | 58 | 58 | 0/0 |
