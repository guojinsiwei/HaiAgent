# Delta 与 R11 五基准配对实验

2026-12-17 在 surf3 上启动。目录为 `/mnt/data3/surf3/delta-five-20261217/core`。完整题目、镜像 ID、价格和 2026-12-17 21:14:16 的运行快照见 [campaign-20261217.json](campaign-20261217.json)。

| 基准 | 抽样 | 单题求解上限 |
| --- | --- | --- |
| AppWorld | 官方 test_normal 里 6 个不同任务族，每族 1 题 | 120 分钟 |
| Terminal-Bench 2.1 | 按 2.1 任务清单、题面、镜像与测试选 6 题 | 120 分钟 |
| LongCLI | CS61 4 题，AP1400 2 题 | 120 分钟 |
| SWE-bench Verified | 4 个仓库共 6 题 | 120 分钟 |
| SWE-bench Pro V2 | 3 个仓库各 2 题 | 50 分钟 |

每题两臂同环境独立求解，整题计时剔除模型排队。共用 8 个 worker 和 4 个模型请求位，单题沿用 400 请求、600 次工具、50 元的保守预算约束。下游评分仅在隔离环境进行，工程中断单列。采用就绪环境抽样，排除 R11 本轮进化使用的任务族和代码仓库，包含历史基线用过的题。每个基准只做小规模配对检查。

## 模型和价格

RelayCore 的 `gpt-6.1-terra`，low。预检从 surf3 通过固定伦敦节点发出，禁止回退。单次预检 29 Token，单独记在 `model-check`。每个物理请求都有 `parent/audit/provider-events.jsonl` 和 `host-ledger.jsonl` 两份记录。服务端只返回模型别名，具体版本未披露。

根据 [RelayCore 公开价目](https://api-cn.relaycore.cn/api/v1/model-plaza) 和 Pro1 分组倍率 0.12 估算，每百万 Token 非缓存输入 0.12 美元、缓存读取 0.006 美元、输出 0.60 美元，三项均为同组 6.2 Sol 的一半。单题预算仍按上轮保守预留标准计算，与账单扣费分开。

## 调度与复查

首批 AppWorld 与 SWE-Verified 的八个实例由 `schedule.py` 运行。LongCLI 的首份空测暴露出依赖和原题文件清单问题，未派发付费实例。补齐 GoogleMock，并用 AP26 替换存在文件清单问题的 cats。TB2.1 以离线包安装评分依赖。详情见 [终端基准预检](term/README.md)。SWE-Pro 保留 Git 子模块树，独立检验了空补丁和官方参考补丁。

首批结束时 `../handover.py transfer` 取得原控制器锁，核对已有作业终态，自动接续新题单。接续入口按 `term.adapter_long` 和 `swe.adapter_pro` 验证新题单，旧控制器只认原版适配文件，因此交接前旧进度文件中可能标出 SWE-Pro 暂缓。接续后不再用初始入口重启，避免错误装载适配器。可在上述 core 目录执行以下只读检查。

```sh
PYTHONPATH=.:ops:finish:.. venv/bin/python -B ../report_five.py --all
tail -n 10 logs/transfer.log
```

## 题单

### appworld

`b6d1104_1`、`042a9fc_3`、`bde252e_1`、`ff58e36_2`、`d18139b_2`、`31dc501_2`

### tb21

`log-summary-date-ranges`、`cancel-async-tasks`、`regex-log`、`circuit-fibsqrt`、`gcode-to-text`、`large-scale-text-editing`

### longcli

`cs61_fa24_hog`、`cs61_fa24_hw08`、`cs61_fa24_ants`、`cs61_fa24_scheme`、`ap1400_2_hw35`、`ap1400_2_hw26`

### sweverified

`pydata__xarray-7229`、`pytest-dev__pytest-10081`、`pylint-dev__pylint-4970`、`sympy__sympy-13757`、`pytest-dev__pytest-7205`、`pydata__xarray-3095`

### swepro

`instance_ansible__ansible-be2c376ab87e3e872ca21697508f12c6909cf85a-vba6da65a0f3baefda7a058ebbd0a8dcafb8512f5`、`instance_ansible__ansible-fb144c44144f8bd3542e71f5db62b6d322c7bd85-vba6da65a0f3baefda7a058ebbd0a8dcafb8512f5`、`instance_internetarchive__openlibrary-f3b26c2c0721f8713353fe4b341230332e30008d-v0f5aece3601a5b4419f7ccec1dbda2071be28ee4`、`instance_internetarchive__openlibrary-123e6e5e1c85b9c07d1e98f70bfc480bc8016890-v2733ff199fb72f0d033a30dc62cb0a4742e3a7f4`、`instance_qutebrowser__qutebrowser-0fc6d1109d041c69a68a896db87cf1b8c194cef7-v2ef375ac784985212b1805e1d0431dc8f1b3c171`、`instance_qutebrowser__qutebrowser-0b621cb0ce2b54d3f93d8d41d8ff4257888a87e5-v2ef375ac784985212b1805e1d0431dc8f1b3c171`
