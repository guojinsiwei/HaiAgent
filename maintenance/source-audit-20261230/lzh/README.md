# Delta v4D 系列与断点评测代码（2026-12-30）

本次基于 [PR #9](https://github.com/guojinsiwei/HaiAgent/pull/9) 合并后的 `cea3415a`，新增 554 个文件并更新 6 个 DSH 维护文件。目录内的 [manifest.json](manifest.json) 记录每个文件的 SHA-256、大小和 Git 对象 ID。

| 工程 | 原版本提交 | 文件数 | 本地离线测试 | 主要变化 |
| --- | --- | ---: | ---: | --- |
| [Delta_v4D](../../../Delta_v4D/) | d52e507 | 57 | 108 | 给分支分配独立种子，选择初始探索路线 |
| [Delta_v4D2](../../../Delta_v4D2/) | a12b034 | 57 | 112 | 扩大起始候选范围，结合工具回执跟踪选定路线 |
| [Delta_v4D_Lite](../../../Delta_v4D_Lite/) | 6407aa4 | 58 | 111 | 合并 Solver 已读的历史面板，保留当前状态 |
| [Delta_v4D_Flow](../../../Delta_v4D_Flow/) | 6c67d22 | 61 | 117 | 精简每轮上下文，支持按需读取和独立操作同轮执行 |

四个工程都直接保存源码。表中提交号来自各自的原始工程。本次按文件核验了四个工程及其 v4 基线的五份源码清单。四个版本的 src 和 verification 与原始发布清单一致。四份 README 中的部署路径已替换，原始版本锁中的 README 哈希仅用于识别历史版本。校验公开副本时请使用本次增量清单。

[experiment_records](../../../experiment_records/) 收录 322 个脚本、配置和说明文件，涉及 SWE-Verified、SWE-Gym、Terminal-Bench 和 AppWorld 的断点续跑、DSH 反馈与交接、EAGer 分支分配及评测统计。另附断点报告的三个生成脚本和 HLD 父版测试引用的两个样例。报告重算、历史回放和部署脚本需要原实验数据与环境。完整调用轨迹、运行回执、凭据和已安装依赖未随源码提交。

## 公开副本的运行范围

157 个文件中的主机名、工作目录、路由地址或凭据绑定信息使用了示例值。含有 .invalid、EXAMPLE_ 和 LOCAL_ 占位符的部署脚本仅供阅读或离线验证，不能直接连接原实验环境。历史部署脚本中的原始文件摘要保持原值，不用于对公开副本重新签名。增量清单逐项列出处理类型、原始和公开文件的摘要。

## 复核方式

从仓库根目录运行 `python maintenance/verify_snapshot.py` 可校验源码清单。四个工程的测试需要 Node.js 24.4 或以上、HLD_cli 和 projects/kz-dsh 的本地 DSH 依赖，Windows 还需要 Git Bash。父版测试读取 HLD_cli/.runtime/historical-baseline/src 下的 36 个 mjs 文件。在新检出目录中，可从 projects/tb2-hld-mechanism-ab10-20261022/baseline/src 复制这些同内容文件到该位置。然后分别进入四个工程目录运行 `npm --offline test`。默认配置冻结自动回滚，本次未验证手动恢复检查点。

本地离线套件共通过 536 项，共用用例按版本分别计数。其中表内四版 448 项，DSH 两组 24 和 39 项，交接 3 项，SWE-Gym 13 项，断点评测指标 8 项，独立读取 1 项。39 项测试按 dsh-rs12-rb08-official-20261224/stage_local.py 的文件清单在临时目录组装共享模块，3 项交接测试使用模拟主机。另通过 EAGer 分支生成和配额分配断言。没有启动服务器实测。
