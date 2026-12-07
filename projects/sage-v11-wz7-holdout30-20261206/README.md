# WZ7 SAGE v11 独立题单评估

本次使用 SAGE v11.0.0、GLM-5.3-Flash low、环境 seed 0 和官方评分。30 道 OSWorld Verified，最多 5 个任务同时运行。每题上限为 50 次 GUI 动作、150 次项目模型调用、8 次辅助格式修复。新增共享额度为 2,000 万 Token，原账本历史支出和预留继续保留。实际模型与 GUI 并发分别由线上回执核验。

选题使用 OSWorld Verified 原冻结测试划分，排除既有 SAGE 训练、验证和测试题以及 v8/v9/v10 审计题。排除与这些题同组的精确指令，保留之前的 Google Drive 跳过规则。先按应用分层分配 30 个名额，再按固定种子和题目 ID 的哈希排序。选题过程只读取任务清单和任务配置。已有的 30 题回归成绩使用另一题单，如需比较方法效果，应按相同题目 ID 对齐正式成绩。

远端目录为 `/data/share/lizh639/sage-v11-wz7-holdout30-20261206-no-drive`。部署轮次、题目及源码哈希见 [LAUNCHED.json](LAUNCHED.json)。初抽题单含有一项 Drive 依赖，相关零调用预检另有[回执](STAGED-before-drive-check.json)。从仓库根目录用 `python projects/sage-v11-wz7-holdout30-20261206/status.py` 刷新 [LATEST.json](LATEST.json)。其中 `live` 表示进程身份已验证，`actual` 表示当前 worker 已收过模型回复并产生过 GUI 效果。
