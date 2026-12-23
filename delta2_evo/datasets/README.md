# Delta2-Evo 训练数据

[pilot.json](pilot.json) 在两个官方 train 划分内分别抽取 12 道训练、6 道验证。验证只用于筛选后的整组比较。按种子和场景或仓库名的 SHA-256 排序，前约 20% 的组固定留出。组内确定性打乱，组间轮流抽样。扩样保持同一种子和同一划分。公开基准测试题不进入索引。此处的隔离范围限于这两份训练集内部，未对其他基准全文去重。

- AppWorld 0.1.0 来自原安装的 `data/datasets/train.txt`，按[官方场景定义](https://github.com/StonyBrookNLP/appworld/blob/main/src/appworld/task.py)去掉标签和任务编号分组，90 题、30 场景，留出 6 个场景。
- [SWE-Gym 原始 train](https://huggingface.co/datasets/SWE-Gym/SWE-Gym/tree/bb94ed9e39bbeb96a7fcbfb533b80f25a7fd59cb/data) 校验整个 Parquet 文件后仅提取 repo 和 instance_id。2,438 题、11 个仓库，验证留出 bokeh/bokeh 和 getmoto/moto。两份索引都不含题面、补丁或答案。

在项目根目录运行，输出路径必须未使用。

```sh
python -B delta2_evo/datasets/build.py pilot-copy.json
python -B delta2_evo/datasets/build.py all-train.json --all
python -B -m unittest delta2_evo.datasets.test_datasets
```

## 受信宿主

[host.py](host.py) 的 `evaluate` 在 Linux 宿主上按清单核对单题，准备新环境并调用一次 `solve(spec)`。回调接收求解容器的 image、dockerArgs、environment、workspace、taskInstructionPath。由外层挂载只读求解器、策略和隔离的计费代理，按 environment 设置进程环境，在容器退出清理后返回 True。不得挂载评分目录、宿主凭据、完整数据集或 Docker 套接字。适配器完成评分后写入 official.json，返回环境哈希。求解、环境、结算或评分故障单列。

AppWorld 需要原安装的 app_data、对应本地 app_image 和项目 [world_server.py、appworld_guard.py、client.py、grade.py](../../projects/appworld-hld-recuris70-20261020/)。求解端通过内部网络操作独立世界，只有评分端挂载完整数据并执行 evaluate_task。

SWE-Gym 需要 gym_parquet、PyArrow、Docker SDK、可编辑安装的[官方评测分支](https://github.com/SWE-Gym/SWE-Bench-Fork/tree/242429c188fcfd06aad13fce9a54d450470bf0ac)，以及预置的单题镜像，标签为评测器生成的 instance_image_key。按照[官方仓库的 Git 清理提醒](https://github.com/SWE-Gym/SWE-Gym#swe-gym-environment)，仅导出指定提交的工作树并重新初始化仓库，另存可信索引以提取改动。空补丁也提交给 run_instance。仅在官方评测日志有效时按 resolved 计分，缺日志或评分器异常保留原补丁待复核。

本地单元测试覆盖真实索引、训练验证隔离、公开任务准备、宿主参数、官方回执格式与错误分支。实际 Docker 世界启动、求解和评分需要独立环境验收。
