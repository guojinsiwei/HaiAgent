# WZ7 SAGE v9 / v10 配对测试

两版各跑同一批 30 道 OSWorld 题，单组最多同时派发 5 道。排序规则是 `SHA-256(运行目录名 + "|" + 题目 ID)`，从 v8 冻结题单中的 66 题取前 30，选题过程不读分数。此前已用过这批题的轨迹做版本诊断，本次结果适用于这批配对回归题。冻结题目与两个 wheel 的哈希记录在 [LAUNCHED.json](LAUNCHED.json)。

沿用 WZ7 原模型入口、原生桌面和官方评分。两组均用 GLM-5.3-Flash 的 low 档、环境 seed 0、50 步 GUI 上限和 150 次项目模型调用上限。原辅助格式修复预算每题至多 8 次。v9 和 v10 保持自身默认语义记忆行为。两组共用新增 40,000,000 Token，旧账本和未知预留保留。

WZ7 目录为 `/data/share/lizh639/sage-v9-v10-wz7-paired30-20261206`，两组分别写入目录里的 `v9` 和 `v10`。从仓库根目录可运行 `python projects/sage-v9-v10-wz7-paired30-20261206/status.py` 读取当前进度和配对评分摘要。状态脚本同时更新 [LATEST.json](LATEST.json)；其中 `live` 是已核验身份的当前 worker 数，`actual` 是当前 worker 中已经产生模型回复和实际 GUI 动作的数量。
