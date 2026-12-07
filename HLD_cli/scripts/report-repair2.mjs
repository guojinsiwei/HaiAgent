import {readFileSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
const out=new URL('../verification/v7-repair2-20261202/',import.meta.url);
const read=n=>JSON.parse(readFileSync(new URL(n,out),'utf8'));
const offline=read('offline-gate.json'),paid=read('paid-gate.json'),ledger=read('paid-ledger.json'),start=read('START-VERIFY.json');
const tokens=ledger.requests.reduce((s,r)=>s+['input_tokens','output_tokens','cache_read_input_tokens','cache_creation_input_tokens'].reduce((n,k)=>n+(r.usage?.[k]??0),0),0);
const active=start.rows.filter(r=>r.state==='running'),live=active.filter(r=>r.completed_model_responses>0);
const original='254de040efb63c4ed941b592808d4ad60ffc282ac20fb9ad072e2b2c5df3b448';
for(const [name,hash] of Object.entries(offline.sourceHashes))if(createHash('sha256').update(readFileSync(new URL('../src/'+name,import.meta.url))).digest('hex')!==hash)throw Error('Source drift '+name);
if(!offline.passed||!paid.passed||JSON.stringify(offline.sourceHashes)!==JSON.stringify(paid.sourceHashes))throw Error('Acceptance gates are not consistent');
const report=`HLD V7 repair2 修复与验收记录（2026-12-02）

本版本直接在冻结 HLD V7 上修复。V7 full-integration SHA256：${original}。
修复版 full-integration SHA256：${offline.sourceHashes['full-integration.mjs']}。
上一候选及历史轨迹保留，源码锁同时覆盖所有 src 模块和恢复脚本。

重复执行保护已接入生产 FullTask/Policy：确定状态未变化、完整回执重复三次后，下一次同观察被拒绝并排入语义路线重评。动态查询使用短暂退避，真实修改和新输入仍可执行；不把守卫拒绝当作实际执行，也不结束任务。恢复失败按目标与工作区状态持久化去重，成功恢复上限保持原值，生产 backtracking 仍关闭。

Critic 区分真实检查与打印/哈希/弱检查，绑定公开要求和当前完整回执；缓存有效判断并支持恢复，格式错误和网络失败不缓存。已结算的结构错误最多修复一次，计入原请求及费用上限。标题、说明和公式保留为解释实际要求的依据，产物、数值目标、容差与否定条件仍须验收。最终正例展示实际执行的内联检查代码与保存的完整数组，不依靠自称“通过”的摘要。

上下文保留真实证据、未解决义务、探索结果、验证候选和交付物。五条真实状态投影均不超过 8000 字符且仍有实际回执。压缩使用原生 DSH 流程与计费：确认输出截断后下一次可用 8192 输出 Token，正常结束后恢复 4096。任务总预算未降低。原生 DSH 零网络烟测验证了实际分发上限 4096→8192→4096。

最终完整离线测试：${offline.tests.passed} 通过，${offline.tests.failed} 失败，${offline.tests.skipped} 平台跳过。跳过项为 Linux 专属 literal-cd 测试及当前 Windows 无法创建链接的测试，未计入通过数。历史陈旧测试协议已对齐，缺失的两项 DSH 依赖使用工作区现有同版本包解析；没有以跳过掩盖旧失败。

全部 29 条轨迹回放：${offline.replay.allowed} 次放行，${offline.replay.blocked} 次重复被拒；已识别的状态变化动作和公开检查误拦均为 0。历史命令未执行，后续归档事件仍是条件输入；这些数字不代表反事实解题成功率或已实现的 Token 节省。

最终 8 项模型/证据验收通过：完整保存结果与恢复缓存、部分验证拒绝、真实 distribution 成功保留、gcode 弱证据本地拒绝、WAL/FEAL/video 原生工具续答、V3 规划协议恢复。三个续答均产生有效 Bash command/description，并由实际守卫判定为新动作；生成的命令没有执行。后续仅复测修改过的组件，其他通过项按完整静态依赖闭包哈希复用，paid-gate.json 明确记录来源。

累计 ${ledger.requests.length} 次付费请求，${tokens} Token（包含缓存读取/写入），配置价格估算 ${paid.cumulativeEstimatedCny.toFixed(8)} 元，未知用量 ${paid.unknownRequests} 条。所有失败、格式修复与复测记录保留在 paid-ledger.json 和 batch-001..004；费用估算不等同于供应商账单。

真实实验根：${start.root}
观察时间：${start.observed_utc}
监督状态：${start.state}；当前 running ${active.length} 条，其中已有完整模型回执 ${live.length} 条。
五题为 distribution-search、fix-git、db-wal-recovery、extract-moves-from-video、gcode-to-text。冻结 V7 与修复版各一次，共 10 次，2 总并发、每组 1；共同使用 deepseek-flash、temperature=0、thinking=disabled、400 请求、600 工具、7200 秒、每题 20 元，和上一轮新鲜对照一致。每条任务先通过零调用原生预检，不自动重跑付费失败。

官方评分仍决定任务成功；成功率与总 Token 改善须依据这批真实运行结果。此五题用于诊断回归，未恢复全量 89 题，也不能作为全量代表性成绩。
`;
writeFileSync(new URL('ACCEPTANCE.txt',out),report);
console.log(JSON.stringify({report:new URL('ACCEPTANCE.txt',out).pathname,tests:offline.tests.passed,paid_checks:paid.tests.length,cumulativeRequests:ledger.requests.length,cumulativeTokens:tokens,estimatedCny:paid.cumulativeEstimatedCny,running:active.length,with_model_responses:live.length}));
