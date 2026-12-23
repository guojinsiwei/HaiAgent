# Delta2-Evo 共用传输

固定版和进化版都由 DSH 宿主使用同一入口。此模块处理 RelayCore 的 GPT Responses 协议，固定 `gpt-6.2-sol`、low 和最多 16,384 个输出 Token。它不读取密钥文件，不修改全局 fetch，也不直接访问网络。桌面离线测试只使用内存中的模拟流。

`stream.mjs` 的解析逻辑提取自 2026 年 12 月 14 日 v8p 部署所用计费模块（SHA-256 前缀 `cddabee04863`）。保留分块换行解析、终帧用量结算和受损流隔离，增加工具调用增量与最终参数的一致性检查。提交、换路、Critic 和复核由原求解器负责。

## 宿主契约

可信的宿主为每次独立尝试创建空目录，准备预算服务、已核实的入口回执和固定出口代理，然后只向 DSH 对应模型适配器提供返回的 fetch 函数。

```js
import { createResponsesGuard, gptRequestScope, readTransport } from './responses.mjs';

const send = createResponsesGuard({
  directory, experiment, task, arm, key, budget, ingress, proxy, maxRequests: 400,
});
const response = await gptRequestScope.run({ role, number }, () => send(url, init));
// 任务结束、所有请求结算后读取。
const receipt = readTransport(directory);
```

- `init` 为 Responses POST，含 Bearer 认证、JSON 请求及求解截止时间关联的 signal。所有角色包括 Planner、Solver、Critic、压缩与模型评分都要在物理请求前提供实际角色及逻辑请求号。独立 Monitor 禁用。
- `budget.reserve(endpoint, {signal, body})` 每次调用返回独立的非空字符串租约。账本必须根据模型、输出限制及适用输入上界执行真实的任务与批次预算。只有明确结算后才让 `budget.settle(lease, usage)` 成功返回。用量未知时传入 null，服务应保留预留并协调账单。调用方不能把 null 当成零用量。
- `ingress` 由实验机受信任的预检产生，包含 utc、endpoint、host、peer、tls、http_head、fallback=false 及两份 origins。来源记录格式见本目录测试。使用已复核的广东节点，兼容原实验已获准的伦敦线路。三小时内的双来源证明须在每次发出请求前仍然匹配。
- `proxy` 固定 peer、endpoint 和 fallback=false。其 `post({endpoint, peer, lease, headers, body, signal, redirect})` 必须通过受控出口只发一笔请求，依据 IP 锁定实际连接和每次重连，核对 TLS 证书及实际对端，禁用 DNS 回退、重定向与隐式重试，遵守超时和取消，返回标准 Response。这里检查回执和代理声明，实际网络隔离与连线验证由宿主和代理执行。没有这些条件时不能进行付费调用。

## 计费和训练准入

一条物理请求对应一笔租约，按任务、分组、时间和角色关联日志。缓存读写与普通输入分别计数。R4.2 在完整结算后允许一次有条件的重新生成，适用于空输出的瞬时故障、返回 ID 变化和工具参数冲突。只用于本地函数，要求旧回复尚未交付、模型身份匹配且无服务端拒绝。丢弃整条旧回复，保持同一逻辑请求号和请求体哈希，使用新租约。两次都计入物理调用和单题预算。损坏或断流的输出不会交给工具，未知费用保留并停止该次尝试。禁止在传输恢复耗尽后自动重复整题。

网关单独解析 SSE 终态。宿主保留 `reserved → headers → terminal → settled` 四条记录，按租约和模型侧逐笔比对。只把 settled 计入用量，终态用于核对。只有本地结算确认丢失时才允许按同一租约和相同用量再确认一次。准入和训练汇总均要求 `readTransport(directory,{requireHost:true})` 通过。旧版本不含 terminal 记录，沿用原版本读取历史成绩。

`readTransport` 从 `provider-events.jsonl` 汇总 requests、retries、tokens、unsettled、roles 与 versions。遇到重复租约、损坏回执、无法读取目录、ok 为 false 或身份不符合实验登记时，排除整次尝试。只返回别名则具体版本未披露。最终入组还需要宿主核对产品、官方评分、题目和运行身份、工程状态以及外部账本。新的工程补跑使用新目录与独立预算，保留原尝试费用，禁止跨尝试合并成绩。

在项目目录运行 `node --test infra/responses.test.mjs` 进行离线验证。
