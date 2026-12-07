# SAGE 1.x / 2.x 历史实现

此目录保存整理前的源码、测试和使用说明。当前安装包只发布 `src/sage3`。

在 SAGE 根目录使用 Windows PowerShell 重现历史版本：

```powershell
$env:PYTHONPATH = (Resolve-Path legacy/src).Path
.venv/Scripts/python.exe -m sage --help
.venv/Scripts/python.exe -m unittest discover -s legacy/tests -v
```

历史代码使用原有模块名 sage / sage2。下面命令中的 python 应使用 SAGE 的虚拟环境并设置上述 PYTHONPATH。原实验 runs 目录保持原位置。

SAGE（Semantic Exploration Guided by Experience）用 OpenCUA 根据截图操作桌面或网页。正常推进时，每一步只调用动作模型。界面连续停滞时，规划器结合本题观察提出另一条路线及其生效条件。模型声明完成后，核验器检查目标和可见证据。三种职责默认由同一份 OpenCUA 权重承担。

## SAGE 2.0 的 OSWorld 对照配置

`sage2.run` 和 `sage2.OpenCUAClient` 是独立的 Python 入口。SAGE 2.0 使用原有的最近四步动作记录、停滞后规划和完成核验，向 GLM 直接发送桌面截图的 PNG 字节，以桌面原始像素解释点击和拖动。动作模型只看当前帧，核验器可以按需请求一张历史帧。OSWorld-V2 实验使用 1920×1080 桌面。

默认 `sage2.PROFILE` 对齐 OSWorld-V2 的 VLAA 接口。GLM 使用 `glm-5.3-flash`、温度 0、`reasoning_effort=low`，每个角色每次最多生成 8,192 Token。动作请求使用接口默认图像细节，辅助角色使用 `high`。每题最多 50 次外层决策、150 次模型调用，所有角色共用调用额度。SDK 请求超时 180 秒，自动重试为零。正式实验的外部执行器负责在 7,200 秒终止单题。每个已返回的请求按服务端用量计数。

在已按题目配置并重置的 OSWorld 虚拟机中，可以借用同一个 DesktopEnv。下例中的 `desktop`、`observation` 和 `task` 分别是当前实例、它的初始观测和官方题目配置。

```python
import os
from pathlib import Path

from sage.agent import Trace
from sage.environments import OSWorldEnvironment
from sage2 import OpenCUAClient, run

with OpenCUAClient(base_url=os.environ["SAGE_BASE_URL"],
                   api_key=os.environ["SAGE_API_KEY"]) as model:
    result = run(task["instruction"], OSWorldEnvironment(desktop, observation), model,
                 trace=Trace(Path("runs/osworld-sage2-example")), task_id=task["id"])
```

正式分数由基准的原生评分器给出。原版 SAGE 的命令和配置见下文。

SAGE 2.0 的动作解析支持自然语言包裹的独立 GUI 调用、多个完整代码块，以及 `kind/args` JSON 和滚动 JSON。多动作回复会完整校验，每次只派发第一项，再依据新截图重新决策，后续动作不缓存。`moveTo + dragTo` 作为一次拖动，常见 `duration/interval` 参数经过数值检查后使用现有执行器的时序。未知函数、非字面量、越界坐标和未闭合代码块仍会返回解析错误。

重复动作保护保留最近十二次派发的截图和动作。在相似界面上，同一种动作和相近坐标已经出现三次时，下一次重复会在派发前被拦截，规划器收到具体阻塞动作并提出替代路线。它也检测返回先前界面的来回循环。候选仍重复时沿用有界纠错终止，所有规划与纠错计入相同调用预算。该检测使用缩略截图近似比较，细微界面变化可能影响判断，真实效果需结合基准评分验证。

当前三角色按需串行运行，共用同一模型。`sage.learning` 支持从训练轨迹提出规划触发策略，经独立配对验证后登记，并通过 `sage2.run(..., policy=Policy.load(path))` 加载。可变策略范围为停滞阈值和回访界面时是否规划；OSWorld 对照批次采用固定策略，未执行跨任务策略更新。

## 快速运行

需要 Python 3.11 或更高版本。在此目录执行以下命令。Windows PowerShell 的示例如下。

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[browser]"
.\.venv\Scripts\python -m playwright install chromium
```

模型服务可以独立部署在 GPU 机器上。OpenCUA 官方提供 7B 和 32B 检查点的 vLLM 启动方式。下例在 GPU 主机本地提供 7B 服务，应使用支持该检查点的 vLLM 版本和官方自定义模型实现。[OpenCUA 模型与坐标说明](https://github.com/xlang-ai/OpenCUA/blob/main/model/README.md) · [7B 权重](https://huggingface.co/xlangai/OpenCUA-7B)

```bash
vllm serve xlangai/OpenCUA-7B --trust-remote-code --served-model-name opencua-7b --host 127.0.0.1 --port 8000
```

在能访问该服务的机器上运行一个小任务。这个页面在本地浏览器生成，可用于确认按钮点击和答案返回。

```powershell
$env:SAGE_BASE_URL = 'http://127.0.0.1:8000/v1'
.\.venv\Scripts\python -m sage run --url 'data:text/html,<button onclick="this.textContent=42">Reveal</button>' --goal 'Click Reveal and report the number shown on the button.' --out runs/first
```

可用 `--browser-executable` 指定系统 Chrome，跳过浏览器下载。服务有鉴权时通过 `SAGE_API_KEY` 提供密钥，模型别名通过 `--model` 或 `SAGE_MODEL` 设置。浏览器运行在独立会话，默认无界面。传入 `--show` 可观看。每次运行使用新目录，重试请指定另一目录。

下文的 `sage` 指这个虚拟环境里的命令，可在 Windows 直接写成 `.\.venv\Scripts\sage`。

## 一道题如何执行

OpenCUA 每次读取任务、当前截图，以及最近四个动作的简短反馈。图片按 28 像素网格缩放，默认每图最多 768 个网格单元；动作坐标随后映回原始截图。客户端使用 OpenAI Python SDK 调用 vLLM，解析器只接受支持的字面量 GUI 动作。浏览器动作直接交给 Playwright；桌面动作可交给已有的 OSWorld 虚拟机。[SDK](https://github.com/openai/openai-python) · [Playwright](https://github.com/microsoft/playwright-python) · [Pillow](https://github.com/python-pillow/Pillow)

控制器用小尺寸缩略图比较动作前后的界面，并检查是否回到了近期画面。这些信号描述视觉变化，无法直接判断语义进展。默认连续两次停滞后调用规划器，要求给出不同路线、成立前提和一个可见的进展信号。当前路线、最近动作和先前受阻的路线组成有界的任务内记忆。新任务从空记忆开始。

动作回复可以在首行带独立的 `import pyautogui`。解析器略过这行，校验后续动作的名称和字面量参数。收到多个独立动作时，控制器会把解析原因反馈给 Solver，让它只提交下一步。

Solver 声明完成时，控制器重新截图，核验器按原任务检查每项要求的最终状态。对于编辑任务，需要看到内容已修改及保存的证据。核验器可以从最近六个动作的历史帧中取回一张。遇到空回复或无法解码的 JSON 时，每题最多用同一份画面补核验一次，这次请求计入调用数和 Token。核验仍未得到有效结论，或给出明确缺口时，Solver 会收到待办反馈，继续操作或检查结果。在没有执行新 GUI 动作的情况下再次申报完成，本题结束为 `unverified`。内部核验通过记为 `verified`，基准分数由外部评分器提供。

默认每题最多 30 个逻辑 GUI 动作、45 次模型请求。单次动作生成上限为 256 个输出 Token，规划与核验为 160。可用 `--max-image-pixels`、`--solver-tokens`、`--review-tokens` 等参数调整。可选的 `--stop-at-tokens` 根据服务端已返回的输入和输出用量控制下一次请求；最后一个请求的输入可能使总量越过阈值。服务端缺少用量时，总 Token 记为 null，配置了阈值的运行暂停后续调用。连接中断会结束本题，SDK 自动重试已关闭。

## 工作流如何更新

学习器可以改动两处决策：连续几次停滞后重新规划，以及重访近期界面时是否直接进入 Planner。完成核验、GUI 动作权限和资源边界由固定代码管理。训练集用来提出有轨迹支持的改动，验证集用来比较父策略和候选策略。测试集只执行冻结策略。

1. 给实验运行传入 `--split train` 或 `--split validation`、带基准前缀的 `--task-id` 和 `--case-version`。后者记录题目版本、初始状态或随机种子、浏览器及模型权重版本。同题配对保持这些条件一致。
2. 每次运行产生 `result.json` 和逐事件 `events.jsonl`，默认保存按哈希去重的 PNG。外部评分器提供形如 `{"run_id":"…","task_id":"suite:17","score":1.0}` 的 JSON。使用 `python -m sage trial --run runs/17 --grade grade.json` 导出一行训练或验证数据；每个文件以 UTF-8 JSONL 保存。工程缺失分用 null。
3. 从训练记录产生提案，在相同的独立验证题上分别运行父策略和候选策略。候选可以直接通过 `python -m sage run --policy candidate.json` 加载。用量、有效分或配对条件不足时不会登记。验证要求实际触发被改动的分支，整组总分和总 Token 中至少一项改善，另一项持平或改善。

```powershell
python -m sage propose --train train.jsonl | Set-Content -Encoding utf8 candidate.json
python -m sage promote --train train.jsonl --parent-runs parent.jsonl --candidate-runs candidate.jsonl --out policies/approved.json
python -m sage run --policy policies/approved.json --url '<task URL>' --goal '<task goal>'
```

默认父策略为内置版本。连续迭代时，给 propose 与 promote 同时传入相同的 `--policy parent.json`。登记回执含配对证据。该规则比较提供的验证集，泛化能力仍需在独立测试集上测量。

## 接入 OSWorld

在已安装官方 OSWorld 并配置 VM 的环境里安装本包，可以从一份官方任务 JSON 跑到正式评分。启动、题目初始化、`computer_13` 动作、终止信号和 `evaluate()` 使用 OSWorld 原接口。[OSWorld](https://github.com/xlang-ai/OSWorld)

```bash
python -m sage osworld --task task.json --provider vmware --path-to-vm /path/to/guest.vmx --case-version snapshot-and-model-revision --seed 0 --split train --out runs/os-001
python -m sage trial --run runs/os-001 --grade runs/os-001/grade.json
```

SDK 用户可调用 `sage.benchmark.run_osworld()` 借用已有的 DesktopEnv 实例。CLI 自行关闭其创建的 VM。浏览器支持 Unicode 输入；OSWorld 的 `computer_13` 键入适配限 ASCII。桌面拖动和定点滚动可能需要两个原生输入事件，SAGE 将其分别计为一个逻辑动作。桌面接口与评分交接使用测试替身核验，真实 VM 成绩需在 OSWorld 环境测量。

## 代码与验证

| 文件 | 修改位置 |
|---|---|
| `src/sage/agent.py` | 解题循环、路线、证据、调用预算和轨迹 |
| `src/sage/opencua.py` | OpenCUA 请求、图片缩放、动作解析 |
| `src/sage/environments.py` | Playwright 和 OSWorld 的观察与执行 |
| `src/sage/benchmark.py` | 官方 OSWorld 单题运行、评分和回执 |
| `src/sage/learning.py` | 路由策略、训练提案和配对验证 |
| `src/sage/types.py`、`cli.py` | 动作契约、用量和命令行 |

在安装好的虚拟环境内执行 `python -m unittest discover -s tests -v`。要运行全部浏览器测试，请将 `SAGE_TEST_CHROMIUM` 指向已安装的 Chromium 或 Chrome 可执行文件。端到端测试通过本机 HTTP 服务返回固定模型回复，使用真实 SDK 和浏览器点击页面，再从最终截图独立检查效果。真实模型的成功率、耗时与 Token 变化需要连接 OpenCUA 服务后按同题测量。
