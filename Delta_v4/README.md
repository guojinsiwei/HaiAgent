# Delta_v4

这是在冻结版 Delta 上独立修改的五基准复测版。保留上下文感知的语义探索、独立 Critic、原有 Monitor 和求解预算。与早期 Delta2 自进化实验中的 v4 分开管理。

冻结版源码指纹为 `5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6`。本次部署源码指纹为 `d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea`，共 45 个模块。详见[文件指纹](../experiment_records/dv4-five25-20261219/source.json)。

## 行为变更

[目标与复核](src/working-goals.mjs)借鉴 Recuris 的目标验收方式。语义规划器在已有请求里提出最多六个工作目标。每项目标保留验收条件，可选填目标文件和检查命令。通过状态需要本次任务中实际执行的检查回执，目标变化后重新验证。模型声明、未执行的命令和无法运行的测试都不能充当通过依据。独立 Critic 在检查计划与判定阶段均收到目标和现有回执。复核指出的具体缺口会回到求解器，修复提示随工作区变更或三步操作失效。

明确引用的公开说明限读一层、64 KiB。交付检查把确定的文件和有明确问题依据的条件文件合并到原有清单，遇到工时要求时给出实际会话时长。不会自动替求解器写答案或填数字。既有测试只保留断言及 mock 相关行的摘要和行号，检查更改时发一次独立复核提醒。最多跟踪八个文件，每个文件 256 行检查，覆盖工具可识别的路径。复杂 shell 脚本中未暴露的路径、跨多行的断言仍可能遗漏。

[近期回执](src/receipt-history.mjs)在未修改的工作区内保留至多三份近期读取结果，总上限两万字符，遇到写入、命令执行或活动后台任务时失效。更久的信息仍按 ID 分页索取。[路线执行](src/semantic-planner.mjs)把换路建议落到下一项任务。发现重复页或连续读取时，提示根据当前缺口做针对性实现或验证。没有禁读或提前停止。

## 验证与实验

在本仓库的 Delta_v4 目录执行 `npm test`。使用 Node 24.4 以上及仓库内已有的 DSH 离线加载器。Windows 需允许 Git Bash 正常启动。[最终测试记录](../experiment_records/dv4-five25-20261219/run-3.log)含 1 项原版边界对照和 98 项候选版测试。

本次在 surf3 的 `/mnt/data3/surf3/dv4-five25-20261219` 上复测，运行目录为 `five`。基准、题目、镜像及解题预算继承 `dr-five25-20261219`。单独启动新版，原版与 Recuris 复用历史成绩。光追仅修正评分容器的 chroot 权限，原有两份源码分别通过 5 项官方测试。[Delta 补评](../experiment_records/dv4-five25-20261219/delta-path-verified.json)与[Recuris 补评](../experiment_records/dv4-five25-20261219/recuris-path-verified.json)单独保留。AP26 的公开说明冲突仍存在，比较时标记。

在服务器批次目录使用 `five/venv/bin/python -B report.py` 导出状态。将结果保存为本地 JSON，执行 [compare.py](../experiment_records/dv4-five25-20261219/compare.py) 并传入该文件路径，即可按完整题目 ID、实际结算用量和共同通过题计算。默认读取启动快照。该组使用了审计时看过的题目，只用于验证回归。

服务商返回临时不可用且没有官方分的尝试由 [recover.py](../experiment_records/dv4-five25-20261219/recover.py) 单独登记。原始队列派完、总在跑数低于 8 时启动，每题最多一次，所有单题计数归零。正式统计只取新尝试。原轨迹、已结算用量和待核对请求分别留存在旧目录与 report 的 interruptions 字段。首例为 pylint-7080，第 20 次请求收到 HTTP 200 后返回 server_error，未给出用量。原 19 次已知用量为 649,324 Token。
