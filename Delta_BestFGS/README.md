# Delta-BestFGS 0.1.0

基于 BestFGS Slim 的独立版本。它用终端测量来决定整个搜索图中哪一条待执行路线值得优先尝试。一次观测可以影响多个分支。任务成功仍由原有的功能验证和最终复验判定。

## 一次测量如何改变选路

模型在提案时可以用 `evidence_conditions` 声明路线依赖的前提，也可以给探索命令声明要测的 `observation_keys`。例如，一条日志统计路线依赖“整行出现 ERROR 等价于日志级别为 ERROR”。探针从公开输入计算两者是否相等，在 stdout 单独输出一行。

```text
MCTS_OBSERVATION {"key":"whole_line_matches_level","value":false}
```

这行沿用 Delta-MCTS 的回执格式。运行时检查动作类型、命令退出状态、验证结果及执行前后的工作区指纹。符合条件的声明键进入任务内证据账本。同一命令、目录与标准输入构成一个来源，重复执行不会增加票数。输出来源不同也可能依赖同一种错误算法，因此多数票只用于排搜索顺序。

初始规划和后续候选提案都可以看到当前快照的证据摘要。选择器会在候选截断前和跨节点选路时使用证据。支持某条路线的测量可以提升它的优先级，反证会降低优先级。两种读数票数相同时，已有候选里能提供新测量的探针获得一次优先机会。同一争议复测无新增证据时，下一条探针回到普通优先级。若某个图节点有多条来路，回溯优先选前提仍成立的路径。所有路线均受质疑时，现有搜索仍可继续。

## 运行与消融

运行环境为 Python 3.11 或更高版本。CLI 与包的运行时只使用标准库。已有模型服务的环境变量可沿用 BestFGS Slim 的配置。

```sh
python -m pip install ./dist/delta_bestfgs-0.1.0-py3-none-any.whl
delta-bestfgs --help
delta-bestfgs --provider deepseek --model MODEL_ID --workspace SEED_DIR --goal "统计输入日志中各级别的条数" --success-criterion "输出与逐行解析的级别计数一致"
```

默认同时启用证据面板和排序。`--evidence-context-only` 保留相同的证据协议与面板，用原优先级挑选候选。`--no-route-evidence` 关闭这两项。三组采用相同的工具预算和验证要求。每次运行使用独立的快照目录。输出的 `scheduling_trace` 保存所选动作的证据优先级、是否经过已受反证的路径，以及该步新增的测量回执。

## 离线复核

在包含历史归档和同级 Delta_MCTS 项目的源码工作区中，执行 `python -B replay.py` 可重新计算两道 TB2 历史题的五个决策点。脚本从归档读取原始回执、PPM 和日志，按观察顺序逐步加入证据。每个决策点使用固定的人工候选，测试两种候选顺序和三个消融组。归档测量在离线输入中被翻译为新协议，搜索器不接收历史得分或预期选择。完整选择记录见 [historical-replay.json](verification/historical-replay.json)。

| 历史片段 | 公开输入中的测量 | 启用排序后的选择 |
| --- | --- | --- |
| path-tracing | 旧回执报上半图误差占 86.87%，归档图像全量重算为 7.69%，网格抽样为 7.88% | 上半图 → 独立复测 → 下半图 |
| log-summary-date-ranges | 662 行样本中，按级别数出 100 条 ERROR，按全文数出 118 处；另一份回执也给出反例 | 两次都选择按级别字段计数 |

运行源码测试可使用 `python -m pip install -e .` 和 `python -B -m unittest discover -s tests -q`。集成测试在隔离的本地工作区执行命令、生成提交文件并独立复验，可对照固定候选和证据下的真实执行结果。历史回放验证的是选路行为，整题通过率、线上 Token 用量及真实模型主动提出有效探针的频率尚待配对实测。
