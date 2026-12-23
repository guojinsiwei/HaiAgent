# Delta、语义探索与评测脚本增量（2026-12-23）

以 [PR #8](https://github.com/guojinsiwei/HaiAgent/pull/8) 合并后的 `f33ffeb6` 为基准，新增 1,596 个文件，更新 4 个文件，共约 13.80 MB。更新集中在 `delta2_v2_v8p` 的固定配置、插件、策略和测试。新目录包含 Delta v3 / v4 / v4G / v5、Delta2 Evo、R5 至 R12 各阶段实现，也补齐了 BestFGS、MCTS 和早期 Delta2 复制时保留了旧时间戳的模块。

`experiment_records/` 收入研究脚本、评测工具、公开配置与必要的源码锁。包含 DSH 限额、流式响应处理、反馈与交接测试、对照实验工具和 mini-SWE-agent 的上游许可证。部分脚本针对原实验目录，历史 README 中的结果、模型记录和外部文件路径仅作背景。实验运行目录、完整对话与轨迹、凭据、缓存和已安装依赖均未归档。清单按读取时的文件内容冻结，记录原始及入库 SHA-256、Git 对象 ID 和各项脱敏操作。

## 使用归档

- 七个采集脚本使用 `research-host-*` SSH 别名，需要按自己的环境配置。R5 只保留离线回放用的特征及摘要，调用标识已重新编码，测试端点改为代号。R5.1 和 R5.2 的窗口只包含回放所需的投影。部分验证用例保留从公开任务筛选的回归片段。
- 从仓库根目录执行 `python Delta_Evo/r12/runtime/build12.py --native experiment_records/motivation-classics-20261220/frozen --model Delta_Evo/r12/artifacts/model.json --out rebuilt` 可重建 R12。输出目录需尚未创建。运行 R12 的 test_runtime.py 前，将上述 frozen 下的 44 个 mjs 文件复制到 Delta_Evo/.test-base/。
- DSH 维护测试使用 Linux、相邻 motivation-classics-20261220 的 Python 模块和本地 SWE-bench Verified 清单。任务输入由该目录下 data/catalog.py 和 data/split.py 在配有公开指令缓存和对应镜像的环境生成。归档在 ft_common.py 所要求的相对路径下提供一份哈希相符的 deep.py 副本。实际主机仍依赖原部署和锁定的环境。
- 源码完整性可用 `python maintenance/verify_snapshot.py` 检查。需要原始文件字节，勿转换换行符。

## 离线验证

按各套件执行次数合计 595 项通过，跨版本共有用例分别计数。Delta v3 / v4 / v4G / v5 分别为 4、99、110、114 项，Delta2 Evo 和固定 v2-v8p 为 74、11 项。R5、R5.1、R5.2、R6、R7、R8 分别为 9、12、17、22、30、25 项。BestFGS 和 MCTS 为 20、17 项。DSH 限额与响应合并 20 项，反馈 7 项，交接 3 项。交接测试模拟 host 模块，不加载服务器的实验包。R12 的一项运行时集成测试内含 9 项 Node 子测试，仅计一次。

另外，脱敏后的 R5 样例回放与原结果一致，R12 重建得到的 release.json 和 policy.json 与归档内容一致。本次没有执行真实模型请求或服务器实验。部分历史脚本依赖未归档的外部环境和实验产物，未逐一执行。
