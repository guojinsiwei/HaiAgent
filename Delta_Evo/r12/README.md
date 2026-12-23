# Delta R12 · 跨环境的上下文感知语义探索

2026-12-17 在 surf3 的 `/mnt/data3/surf3/delta-evo-r12-20261217` 训练并封装。当前状态为实验候选。冻结 Delta、R11 和独立的五基准对照均保持原样。运行包在 `bundle12/`，加载时使用其中的 `frozen_delta/` 和作为 trainingPolicy 的 `policy.json`。该包依赖原 DSH 运行环境。以 release.json 中的模块哈希为准。

## 训练与选择

训练清单沿用 R11 锁定的训练分区，SWE-Gym 309 条、AppWorld Train 204 条，共 173 道题，33 个仓库或任务族。官方得分为 1 的轨迹 262 条，得分为 0 的 251 条。训练目标只计官方成功。没有混入验证题和五基准对照题。训练使用原轨迹中已有的规划器判断，没有新增付费请求。历史 35,897 条物理请求走 api-cn.relaycore.cn，请求和返回均为 gpt-6.2-sol，具体版本未披露，快照及指纹缺失。逐角色汇总见 [intake.json](intake.json)。

[extract.py](extract.py) 校验清单、原始日志和官方成绩。[forks.py](forks.py) 进一步核对来源、配置、服务端披露的模型、环境、前缀及首请求边界。1,143 次重放动作仅作前置上下文。首次选路后使用最近七次侦察回执，中途复核只使用当前路线的回执。实际发送给规划器的 1,316 次定期复核请求用于观察原生探索选择。

[features.mjs](features.mjs) 将目标、假设、预期、观察和进展编码成 41 个固定语义特征，过滤 AppWorld 操作指南。记忆命中在部分决策点无法还原，距离中的权重为零。模型不接收题号、基准名称、得分、历史命令或任务原文。[learn12.py](learn12.py) 将题目内的相同状态去重，在两个环境间平衡权重。相同探索动作在不同起点相对原生有相反收益时，加大能区分这些起点的特征权重。收益同向时降低相应权重。平局不提供偏好。

训练按开局和中途两阶段拟合加权余弦相似度、球面聚类中心和各自的最低匹配阈值。8 个开局簇、12 个中途簇中，18 个同时包含两个环境的样本。原生分叉优先提供方向，日常复核只有同题的换路与保留路线都出现时才计算关联。候选中 5 类建议深挖，2 类提出并比较替代路线，13 类保持原生。诊断算子和两步或四步窗口由固定规则组合，策略从历史结果学习选择条件。在线只在首次选路后或正常定期复核时介入，紧急换路、验收和预算归原生控制。

## 结果边界

严格核验的 174 个起点中 17 个只有一条分支，157 个能比较，134 个包含原生对照。其中 5 个起点有胜负差异，全部位于 SWE-Gym 的开局。中途 5 类候选由 4 道题的非零关联支持，其中 1 道也提供开局差异，合计仅 8 道题，均为 SWE-Gym。详见 [支持样本审计](artifacts/support.json)。

每一折均从头拟合语义权重、中心、阈值与动作。历史对照只能核对同类动作，未执行这版工作流。各行的“可核对”要求建议动作和原生动作都有记录。没有该动作的历史回执时不猜测结果。

| 训练与留出方式 | 含原生对照 | 给出建议 | 可核对 | 建议胜 / 负 / 平 |
|---|---:|---:|---:|---:|
| SWE-Gym 训练，留出 AppWorld | 41 | 3 | 3 | 0 / 0 / 3 |
| AppWorld 训练，留出 SWE-Gym | 93 | 0 | 0 | 无 |
| 按仓库或任务族留出，合计 | 134 | 24 | 14 | 0 / 1 / 13 |

[报告](artifacts/report.json) 同时给出关闭反馈校正的匹配结果。移除反馈校正时，按组留出能核对的 13 次均为平局，两套选择的样本不同。当前没有可靠的跨环境增益。后续应重点补 AppWorld 的真实同起点分叉和中途复核对照，并在独立样本上实测。训练内动作命中次数不能替代成功率。

## 离线复现

在服务器独立目录运行 `venv/bin/python -B extract.py` 即可从已锁定的 R11 原始数据重建 contexts.json。原始记录留在服务器，本地持有脱敏向量。已有向量时可在本目录用 Python 3.12+、NumPy 和 Node.js 24 执行以下命令。重新封装须指定新目录。Windows 上的本地打包默认从上一级的 .test-base 和 workflow10.mjs 读取冻结源码。

```sh
python -B learn12.py
python -B support12.py
python -B test_train.py -v
node --test test_features.mjs
python -B runtime/test_runtime.py
python -B runtime/build12.py --model artifacts/model.json --out rebuilt
node runtime/verify12.mjs rebuilt contexts.json
```

surf3 打包时额外指定 `--native ../delta-evo-r11-20261217/native --workflow ../delta-evo-r11-20261217/workflow10.mjs --node "$PWD/assets/node/bin/node"`。本地和服务器模型文件 SHA-256 均为 `b52563ca06736377bc15fe7ab548dcef5e220d72950ca754f55e791f60d77669`。23,466 个状态的 Python 与部署版 JavaScript 动作逐点一致。[回放](artifacts/matches.json) 包含只用于表示学习的普通工具观察，不能把这些命中次数视作实际干预次数。
