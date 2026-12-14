# DeltaEvidence Filter 0.2.0

Node.js 22+ 的终端证据插件，派生自冻结 Delta `5e342ae55aae`。对接点位于宿主收到工具回执之后、构造下一轮上下文之前。插件返回展示文本，运行时零第三方依赖。默认模式保留冻结展示层的 stdout 和 stderr，使用能逐字段重建索引的紧凑传输。宿主可以单独试用或验收学习策略。

## 安装与使用

在宿主项目执行 `npm install /path/to/delta-evidence-filter-0.2.0.tgz`。

~~~js
import {createFilter} from 'delta-evidence-filter';

const filter = createFilter({host:'my-agent/model-a',taskId:'case-104'});
const receipt = {id:'E1',tool:'read',category:'read',stdout:'score = 0.977',
  stderr:'',exitCode:0,complete:true};
console.log(filter.observe([receipt]));
console.log(filter.recall('E1').text);
~~~

每个任务各建一个实例，按执行次序分配递增的 E 编号。将 `observe` 返回的非空文本作为本轮新增的证据消息。宿主向模型开放只读的 `recall(id,offset,limit)` 后，它可以按回执编号回取原文及后续分页。`category` 可填 read、listing、search、test、build 等。可选 `command` 可以包含原命令，命令会出现在面板中。退出码和输出完整性未知时传 null。

对可取消或可重试的模型请求，使用 `filter.prepare(receipts)`，将其 `text` 加入请求。只有宿主确认该展示已被消费后才调用 `commit()`，撤销调用 `discard()`。上下文被清空时调用 `resetContext()`，下一帧重新提供可见索引。进程重启由宿主依据自己记录的原生回执和上下文清空事件重建实例。对需要维护本地视图的宿主，`delta-evidence-filter/wire` 导出的 `decodeFrame(text,previous)` 返回新增视图和最近六条回执的索引。格式版本与 0.1.0 的解析器不同，直接交付文本的宿主可以沿用原调用方式。

## 自适配

~~~js
import {learnPolicy,assessPolicy} from 'delta-evidence-filter/learning';

const candidate = learnPolicy(hostId, trainingRuns, parent, measure);
const gate = assessPolicy(candidate, validationRuns, parent, measure);
~~~

`parent` 首代取 null。可选 `measure` 接收编码后的字符串并返回成本，默认用 UTF-8 字节。实验传入 cl100k_base 分词数。每个 run 是 `{host,taskId,steps}`，每步为 `{receipts,inputText,nextText}`，后两项只使用真实工具参数，缺失后继时传空串。三者与报告使用相同的原生动作归一化口径。训练和验收输入均来自已结束的任务。线上仅接收原生回执。

候选在原样展示、重复文本可逆折叠、整行重点摘录、长行窗口以及补充被裁掉的原文片段之间学习选择。补充片段按路径、符号、数值分类。只有同类补证在两道以上开发题实际增加取用证据，才允许学入候选。快照只保存聚合规则和任务分割信息。

验收对照完整正文、固定折叠及已启用的父版。对每个对照，候选都要保住下步已命中的文字证据，且做到总成本更低，或至少两道验证题增加命中且成本增长控制在 8% 内；至少两道验证题须有可评价的证据。通过后可将 `gate.active` 显式传给下一任务的 `createFilter({host,taskId,policy})`。候选试用需 `trial:true`，跨宿主交换试验另外需要 `allowTransfer:true`。旧版策略须用新学习器重新生成。当前实验发布的是默认通用传输，四份学习快照保留 candidate 身份。

完整研究目录里的 REPORT.md 汇总本地数据。`npm test` 运行测试，`npm run replay -- --verify` 逐项复算全部轨迹。研究复现依赖同一工作区的上一版和历史归档。安装包只含插件及说明。
