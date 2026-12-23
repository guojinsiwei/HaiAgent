# Delta_v4G

本版用于单独测量工作目标机制的改动。基于 2026 年 12 月 19 日的 [Delta_v4](../Delta_v4/README.md)。保留其语义探索、Monitor、Critic 和提交流程。运行源码指纹为 `e73c5817690869eea787655cb561c95deba31721c86bf554c50b93a0cdbea466`。父版实验锁为 `d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea`。

## 工作目标

Planner 可在发现可运行的测试后为已有目标补充检查。相同检查的描述改写不会重置目标。Solver 也可通过 `kz_update.goal_bindings` 指出任务内已执行的具体检查。框架读取原始回执，校对目标版本、前置条件、执行身份、输出断言和目标文件。状态变化或新失败会使旧结论失效。工作目标的局部检查通过与整题得分分别统计。

只在匹配已执行的目标检查时对齐默认工作目录及正数超时参数。保留实际命令和环境变量的差别。AppWorld 直接调用客户端进行只读文件查询时，还会检查调用前后和回填时的状态版本。缺少可追溯结果时保留待检状态。原有执行权限、缓存键和官方评分保持不变。

## 验收和实验

在本工作区从此目录运行 `npm test`。包含真实片段回放、原生 DSH 工具执行与离线模型回复、AppWorld 状态变化、版本失效和 v4 提交流程的逐字核对。见[隔离测试](verification/isolation.test.mjs)及[测试记录](../experiment_records/dv4g-25-20261219/final-tests.log)。

在 surf3 独立目录 `/mnt/data3/surf3/dv4g-25-20261219` 运行上批同一份 25 题，逐题核对镜像与任务记录。每题重置计数，8 个工作位。Recuris 沿用前一批 24 道已评分的结果，另取 `recuris-traps-retry-20261219` 的 `61810_traps` 新尝试。两组求解都用 RelayCore `gpt-6.2-sol`、low，单题 50 元、400 次模型请求、600 次工具调用。SWE-Pro 限时 3000 秒，其他基准 7200 秒，排队时间排除。

运行 `five/venv/bin/python -B report.py --brief` 查询共同评分与共同通过集合。运行 `five/venv/bin/python -B audit_goals.py --brief` 检查工作目标更新。数据为运行时快照，服务端未提供的模型快照或后端指纹记为缺失。
