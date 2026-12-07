# WZ7 v4、VLAAGUI 与 v11 同题比较

复用 v11 的 30 道冻结题的原始字节及顺序。两组各 30 道、各 5 并发，共用已授权的新增 3,000 万 Token。原共享账本的历史支出和未结预留保留。

环境沿用 v11 的原生桌面准备、公共执行池、seed 0 和官方任务评分。共同模型为 GLM-5.3-Flash low，每题 50 个 GUI 动作、150 次项目模型请求和 7,200 秒；v4 沿用 SAGE 每题最多 8 次的辅助格式修复。v4 采用此前实际正式运行中经核验的冻结图 c74de777，与 v11 一致。VLAAGUI 使用已有的生产基线入口、原反思与门控机制，以及自身的输出上限；仅将模型传输接到相同预算账本。

对比保留官方部分分，工程失败和未评分保持缺值。两组结束后协调器写出同题比较。报告给出共有正式分的题数、两边满分数和均分，以及逐题差值、满分独赢数和精确配对检验。

在仓库根目录用 `python projects/sage-v11-wz7-matched-baselines30-20261206/status.py` 刷新 [LATEST.json](LATEST.json)，用同目录的 `export.py` 导出 [COMPARISON.json](COMPARISON.json)。选定题目和预算见 [LAUNCHED.json](LAUNCHED.json)。
