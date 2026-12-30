# Delta v4D · 2026-12-27

## 版本和回退

原版实跑源码 `d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea`，Git 标签 `delta-v4-d5ce0fbb`，提交 `fef0ecdba5ecee6cfd757b481b108e0454775de9`，54 个文件。保留原工作区。新版 `7a6bb7b30210f976fd4a775a1048133594f95551e1b1bfd68de3163fd636afa8`，标签 `delta-v4d-rc1`，提交 `d52e50705af830e6ebb582ce1d834e758ca7535d`，57 个文件。两版压缩包及同名 JSON 逐文件核对了工作区、ZIP 及 Git blob。离线回归见 `release-tests.log`，母版对照 1 项和候选测试 107 项通过。早先在受限环境中原版 Git Bash 测试未通过，换用本机 Git Bash 后复测通过。

在当前目录中执行下列命令可从独立历史包恢复两个版本到新目录。原实验日志、工作区和分支不受影响。

```sh
git clone -b baseline/v4 delta-v4d.bundle restored-v4
git clone -b feature/diverse-routes delta-v4d.bundle restored-v4d
git -C restored-v4d diff --stat delta-v4-d5ce0fbb delta-v4d-rc1
```

## 部署记录

example-host 工作根为 `/EXAMPLE_WORKSPACE/motivation-classics-20261220`，控制器 `v4d-controller-20261227`。仅测试新方法。传输层保留 `arm=delta_v4` 以复用相同条件和评分，使用独立实验目录、`method=delta_v4d`、不同计划 ID、插件指纹和 `routeDiversity=true` 标识新版。按作业 ID 的 SHA-256 独立播种。Solver 1.2，辅助角色 0.3，thinking 关闭，200 轮，400 请求，600 工具，7200 秒，单次输出最多 16384。共 8 个 worker 和 4 路 API 并发。官方 DeepSeek 的 `deepseek-flash`，只连经核验的广东地址 `offline-peer-8.invalid`。回执后端指纹锁定 `73542ed2c8053d571c85d712aa4ac397`，具体模型快照未披露。

| 目录 | 断点 × 重复 | 计划 ID |
|---|---|---|
| v4d-swe0-20261227 | 5 × 10 | a72c746a966944e73ce148e79603fca0299805dd5ef360123fc55978ada4991f |
| v4d-swe1-20261227 | 5 × 10 | 72b07d3383de0be08156baa92ff3f96e368d2d3db00bb93a4de262c5447a6b37 |
| v4d-tba-20261227 | 10 × 5 | 898e67715397e13bd2050e8f0560853cdb82d9a50037b732207de4cd9214dce1 |

三份 `verified.json` 保存了 20 个原始失败断点的离线预检。正式分支的每轮首个 Planner 提示词和工具声明按离线哈希校验。Solver 的首条消息除动态 KZ 面板外逐字节核验，面板中的路线另按本次真实选路事件校验。首次真实进度见 `startup.txt`。快照中的 D2 计数表示路线 ID 为 D2 的工具回执。计划拒绝和工程中断分开记录。检查各目录的 `state.json`、`events-v4d.jsonl`、`runs` 和 `HOLD`。不启动第二套调度。

## 对照口径

沿用既有四组的同任务、同断点、相同观测前缀和重复编号。在父目录中的 `rollout-metrics-20261227` 依赖齐全时运行 `python -B compare.py --fetch` 取得已评分特征，`python -B compare.py` 用缓存重算。行为距离继续采用真实执行的操作类型与目标集合的 Jaccard 距离，按所有组共享的最短动作窗口截断，最长 12 步。单列共同评分、两次均成功的比例、成功路线的距离与覆盖断点数。模型提议、被拒绝动作和内部路线 ID 不计行为多样性。

本次是 20 个历史失败断点上的开发验证，未抽取成功轨迹随机点或新增同一轨迹更晚卡点。各项改动合并评估，暂无法拆分开局和抽样的单独贡献。
