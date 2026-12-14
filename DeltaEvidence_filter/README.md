# DeltaEvidence Filter

面向终端 Agent 的独立证据过滤插件，适用 Node.js 22 及以上。宿主把真实工具返回交给插件，取走本轮新增的面板文本，在需要时凭回执 ID 读取原文。默认使用冻结 Delta（5e342ae55aae）的可移植证据展示层。不同 Agent、模型或工具配置可以各指定一个宿主 ID，用自己已结束的轨迹学习下一版过滤策略。

## 接入

在宿主项目中执行 `npm install /path/to/delta-evidence-filter-0.1.0.tgz`。运行时零第三方依赖。下面的代码可以在已安装包的 ES module 中直接运行。

~~~js
import {createFilter} from 'delta-evidence-filter';

const filter = createFilter({host:'example-cli/model-a', taskId:'build-001'});
const receipt = {
  id:'E1', tool:'read', category:'read',
  stdout:'output/report.csv', stderr:'', exitCode:0, complete:true
};
const panel = filter.observe([receipt]);
console.log(panel);
console.log(filter.recall('E1').text);
~~~

一项任务创建一个实例。为每条原生回执分配递增的 E 编号，多工具调用按一次决策分批提交。宿主可以将 `recall(id,offset,limit)` 包装为只读工具，结果的 `next_offset` 用于继续翻页。`command` 为可选参数，要比较同一操作时，也可以传规范化工具名与参数的 SHA-256 十六进制字符串 `sourceKey`。`category` 可以传 read、listing、search、test、build 等。原生返回未给出退出码时保留 null。

能一次性确认交付时使用 `observe`。异步发送时使用 `const batch = filter.prepare(receipts)`，把 `batch.text` 附到请求，确认交付后调用 `batch.commit()`，发送撤销时调用 `batch.discard()`，随后可用相同 ID 重试。宿主清除上下文后调用 `resetContext()`。原始回执保存在任务实例中；有进程恢复需求的宿主应保留自己的回执日志，并按原次序重建实例。

## 学习与验收

~~~js
import {createFilter} from 'delta-evidence-filter';
import {learnPolicy,assessPolicy} from 'delta-evidence-filter/learning';

const candidate = learnPolicy(hostId, trainingRuns, activeParent);
const evaluation = assessPolicy(candidate, validationRuns, activeParent);
if (evaluation.accepted) {
  const filterForNextTask = createFilter({
    host:hostId, taskId:newTaskId, policy:evaluation.active
  });
}
~~~

首代 `activeParent` 可取 null。两组 runs 均由宿主提供，每条为 `{host,taskId,steps}`。每个 step 为 `{receipts,inputText,nextText}`，后两项取自当前调用和紧邻下一决策的实际工具参数。没有可核实后继时传空串。线上展示仅接收 receipts。

过滤动作包括重点行摘录、同一操作的输出变化、重复输出引用和原样展示。退出码和原展示中的 stderr 保持可见。候选按观察类型分别学习。两道以上独立留出题有可评价的取用证据、原策略已命中的工件全部保住、配对面板字节总数下降时，回放验收给出 active 快照。宿主显式加载快照；回退时选择上一份快照。每次任务固定策略，训练和验证题 ID 随代际保留。正式成功率由宿主独立验收。

## 复现实验

在完整源码目录运行以下命令。实验依赖中包含固定版本的离线分词器。回放读取同工作区内清单指定的真实归档，结果文件仅保存汇总指标、规则、来源与哈希。

~~~sh
npm ci --ignore-scripts
npm test
npm run replay -- --verify
~~~

完整工作区内的实验协议见 experiment/PROTOCOL.md，数据来源见 experiment/trace-manifest.json，逐题结果见 results/replay.json，实验结论见 REPORT.md。对外安装包只含插件、学习接口及使用说明。
