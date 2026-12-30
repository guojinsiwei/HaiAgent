# HaiAgent

李泽昊、霍彦凯和鲁天昱的智能体研究项目。

当前代码覆盖 KZ / KZDSH、HLD 语义规划、SUZ 视觉控制、HAIAgent，以及 Recuris、TACO 等对比方法适配。研究重点为任务内记忆、探索策略、上下文处理和长程任务执行。

## 分工

| 成员 | 主要工作 |
| --- | --- |
| 李泽昊 | 研究思路、核心方法实现、实验设计与结果分析 |
| 霍彦凯 | benchmark 自动化脚本、环境准备、运行管理和结果汇总 |
| 鲁天昱 | 对比算法复现、DSH 接入和复现差异核对 |

## 当前状态

2026-10-26 已整理本地各工程的源码、测试、配置和历史版本。请先看 [源码索引](maintenance/SOURCE_GUIDE.md)，按具体版本进入工程；本次导入的文件校验和离线测试见 [验证记录](maintenance/VALIDATION.md)。

- `projects/`：当前方法、独立候选版本及 benchmark 自动化工程。
- `components/`：共用组件和第三方参考实现。
- `BestFGS/`、`BestFGS_Slim/`、`BestFGS_work/`、`plore_ploit/`、`releases/`：历史实现与演进快照。
- `maintenance/`：源码导航、导入哈希清单和校验工具。

源码按原项目路径保留，方便运行与核对版本。原有三人按周交付安排继续用于协作记录，霍彦凯的第 6、7 周提交位于独立分支和 PR #1。

Recuris 和 TACO 按现有适配范围推进：Recuris 使用冻结版本，TACO 使用题内演化版本。复现说明需写清与原方法的差异。

## 一起修改代码

1. 开始前先同步 `main`，再为本次修改建立分支，例如 `lizehao/exploration`、`huoyankai/benchmark-runner` 或 `lutianyu/taco-adapter`。
2. 一次提交集中处理一个问题，说明改了什么、为什么改。
3. 完成后提交 Pull Request，写清运行方法和检查结果。合并前请另一位同学看一下。
4. 合并后，其他人同步最新 `main`，再继续自己的工作。

小任务和待处理问题记在 Issues 中，标明负责人。遇到代码冲突一起确认保留内容。

## 实验记录

每轮实验记录代码版本、模型、题单、参数和预算。结果保留任务编号、官方评分、运行状态及费用。环境错误、评分失败和算法未通过分别记录；补跑记录原因，不覆盖原结果。

API 密钥、个人配置、依赖目录、容器镜像和大体积原始日志保存在各自环境或约定的实验存储中。仓库提交配置示例、运行脚本、结果摘要和原始记录的存放说明。

## 加入仓库

李泽昊（`guojinsiwei`）管理仓库，霍彦凯账号为 `1sourcegod`，鲁天昱账号为 `Ysky114`。仓库公开可读，协作者接受邀请后可提交分支；权限以 GitHub 当前设置为准。

2026-10-31 补齐转 CV 前的 CLI / 语义规划历史源码：[补齐索引](maintenance/PRE_CV_SOURCE_GUIDE.md)。

2026-12-07 新增研究源码分为三份维护：[全量归档索引](maintenance/source-audit-20261207/README.md)。

2026-12-14 本周 Delta / Delta2 与证据增量源码：[本周索引](maintenance/source-audit-20261214/lzh/README.md)。

2026-12-23 [Delta v3–v5、R5–R12 与 DSH 评测脚本](maintenance/source-audit-20261223/lzh/README.md)。

2026-12-30 [Delta v4D、v4D2、Lite、Flow 与断点评测代码](maintenance/source-audit-20261230/lzh/README.md)。
