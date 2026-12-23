# LongCLI 和 Terminal-Bench 2.1 配对抽样

本批只使用 surf3 的 `/mnt/data3/surf3/delta-five-20261217/term`。控制器按独立计划分别调用 `term.adapter_long.catalog('longcli')` 和 `term.adapter_term.catalog('tb21')`。两组求解均为非 root、无网络、可写工作区 `/app`。任务、镜像、源文件哈希和独立评分预检结果见 [preflight.json](preflight.json)，该文件不包含正式实验分数。

## LongCLI

沿用 2026 年 10 月实验冻结的 [官方提交](https://github.com/finyorko/longcli-bench/tree/2015f37b5c458f2562354de6b415e9182c91af64)。原始材料位于本地 `experiment_records/longcli-v6-raw-paired10-20261001`。由 `pack_long.py` 产生的首批六题包解到 `long6`，另从同一份上游目录提取 `upstream/tasks_long_cli/ap1400_2_hw26` 到 `ap26`。两批文件均对照原 input-manifest 校验。初筛中的 cats 缺少受 P2P 校验保护的 READMD.md，未经修改的 starter 已经无法通过，因此以 AP26 替换。正式使用独立的 adapter_long，勿使用 adapter_term 中的初筛 LongCLI 路径。

评分复用原版 run-tests.sh、F2P 和 P2P，使用本地已有 Debian 12 基础镜像重建 Python 3.12、pytest 8.4.1、uv 0.7.13、CMake 3.31.6、GoogleTest、GoogleMock、OpenSSL 依赖。六题空测均得到 0 且 P2P 全过。另以隔离临时容器重评三份已核实哈希的历史提交，hw08 完整通过，AP35 和 AP26 分别通过 31/43、4/24，均与旧记录一致。独立预检的作答没有写入求解目录。

## Terminal-Bench 2.1

题面、测试和任务定义取自 [官方提交](https://github.com/harbor-framework/terminal-bench-2-1/tree/12b7565679ce5006230b820666353673a133db93/tasks)。所选六题的 task.toml 均指定 20251031 镜像，按本地实际镜像 ID 固定。官方 test.sh 中在线下载 curl 和 uv 的准备步骤改为挂载预下载的 uv 0.9.5、pytest 8.4.1 和 pytest-json-ctrf 0.3.5 离线依赖，保留原始工作区准备、测试与 reward 逻辑。regex-log 的评分阶段额外挂载 Python 3.13.7。六题原始工作区均为 0，隔离临时目录的 regex-log 官方参考解为 1。该抽样未执行榜单多次重复评测。
