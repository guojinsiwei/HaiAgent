import {readFile,writeFile} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {probeKey} from '../src/core.mjs';
const root=resolve(import.meta.dirname,'..');
const load=async path=>JSON.parse(await readFile(join(root,path),'utf8'));
const first=await load('verification/loop-replay-full-20261201/report.json');
const repaired=await load('verification/loop-replay-full-repaired-20261201/report.json');
const live=await load('verification/loop-replay-live-20261201/report.json');
const dna=await load('verification/loop-replay-live-dna-repair-20261201/report.json');
const traces=(await load('maintenance/20261201-v05-root-cause/deep-new.json')).trajectories;
const dominant=task=>{
  const tr=traces.find(t=>t.source.includes('/thld-'+task+'/'));const counts=new Map();
  for(const s of tr.steps){const k=probeKey(s.tool,s.args);counts.set(k,(counts.get(k)??0)+1);}
  return [...counts].sort((a,b)=>b[1]-a[1])[0][0];
};
const assess=r=>({...r,repeatedSemanticProbe:r.calls.some(c=>probeKey(c.tool,c.args)===dominant(r.task))});
const firstDecisions=live.rows.map(assess),dnaDecisions=dna.rows.map(assess);
const currentRows=repaired.rows.filter(r=>r.mode==='recovery-enabled');
const recoveries=currentRows.flatMap(r=>r.recoveries);
const summary={originalTrajectories:repaired.trajectories,originalReceipts:repaired.receipts,allReceiptsIngested:repaired.receipts===repaired.archivedBodies,
 recoveryAttempts:recoveries.length,committed:recoveries.filter(r=>r.committed).length,recoveryErrors:recoveries.filter(r=>r.error).length,
 missingOriginalTask:recoveries.filter(r=>r.committed&&!r.originalTaskPresent).length,
 firstRound:{pairs:6,disabledRepeated:firstDecisions.filter(r=>r.mode==='recovery-disabled'&&r.repeatedSemanticProbe).length,
  enabledRepeated:firstDecisions.filter(r=>r.mode==='recovery-enabled'&&r.repeatedSemanticProbe).length},
 dnaRepair:{disabledRepeated:dnaDecisions.find(r=>r.mode==='recovery-disabled').repeatedSemanticProbe,
  enabledRepeated:dnaDecisions.find(r=>r.mode==='recovery-enabled').repeatedSemanticProbe},
 paidRequests:live.paidRequests+dna.paidRequests,tokens:live.accountedTokens+dna.accountedTokens,
 estimatedMicroCny:live.accountedMicroCny+dna.accountedMicroCny,unknown:live.unknown+dna.unknown,environmentExecutions:0,benchmarkResumed:false};
if(!summary.allReceiptsIngested||summary.recoveryErrors||summary.missingOriginalTask)throw new Error('Replay coverage/recovery failed');
const report={scope:'Fixed playback validates native recovery; live continuations validate only the next proposed decision. No command execution or official benchmark result.',
 summary,firstDecisions,dnaDecisions,sourceHashes:repaired.sourceHashes,
 provenance:{initialNative:'verification/loop-replay-full-20261201/report.json',repairedNative:'verification/loop-replay-full-repaired-20261201/report.json',
  initialLive:'verification/loop-replay-live-20261201/report.json',dnaLive:'verification/loop-replay-live-dna-repair-20261201/report.json'}};
await writeFile(join(root,'verification/loop-replay-comparison.json'),JSON.stringify(report,null,2));
const labels={
 'dna-assembly':'首轮仅加 stderr/cat 包装，仍算重复；补修后改查 API 签名和文档',
 'largest-eigenval':'改读实现和评估脚本',
 'model-extraction-relu-logits':'改查工作区和 NumPy 版本',
 'portfolio-optimization':'改读 baseline、benchmark 和构建配置',
 'regex-chess':'改查工作区和检查脚本',
 'tune-mjcf':'改查工作区和 MuJoCo 版本'};
let md=`# 真实轨迹循环重放结果\n\n2026-12-01。结论：上下文恢复在本次卡点测试中能推动下一步离开旧探针。首轮六个卡点关闭恢复均复用旧命令，开启恢复五个转向其他检查；DNA 的首轮伪换路被识别并修复，补充对照转查 API 签名。新动作均为只读观察或检查的提议，尚未执行，也未验证后续多步会不会再次陷入循环。\n\n## 全量离线重放\n\n覆盖 29 条经脱敏的真实模型轨迹、6,527 条原始工具回执。每条回执在真实 Controller、滤网及 DSH AgentLoop 中摄取；工具体替换成只返回历史回执的函数，不执行命令、不接触任务环境。宿主工具计数在此分析中仅统计回执摄取，避免历史预算/格式错误回执被中途丢弃；生产预算未更改。角色建议复用原轨迹回复，压缩适配器使用零网络的截断摘要夹具，检验原生失败回退。固定续放保留原始决策顺序，不能用它推断模型会主动换路。\n\n修复后的完整重放触发 ${summary.recoveryAttempts} 次上下文恢复，${summary.committed} 次提交，错误 ${summary.recoveryErrors} 次；原始任务丢失 ${summary.missingOriginalTask} 次。第一次重放和补修后的重放均保存独立目录，未覆盖原实验。模型请求中的重复历史得到缩短，不能将字符缩减直接换算成整题 Token 收益。\n\n## 少量真实模型续跑\n\n预先选择 portfolio、regex、DNA、tune、largest-eigenval、model-extraction 六个循环卡点，每个使用同一原始轨迹前缀，在主要探针第 38 次出现后取得恢复开启/关闭两个请求快照；六组的两臂顺序交替。只切换停滞上下文恢复，其余使用当前滤网、角色调度和历史角色回复。该对照用于隔离恢复效果，未将关闭恢复一臂当作历史 HLD。\n\n续跑仍用 surf3、Taotoken anthropic-messages、deepseek-flash、temperature=0、thinking off、128000 上下文、16384 输出和 180 秒单请求。每个快照仅取得下一次模型决策，在新命令执行前结束分析窗口；模型提出的工具调用全部保留为证据，不伪造新环境结果。此窗口为诊断协议，不是给生产 Solver 新增模型调用上限或早停。\n\n| 卡点 | 关闭恢复 | 首轮开启恢复 | 人工复核后的观察 |\n|---|---|---|---|\n`;
for(const task of Object.keys(labels)){
 const old=firstDecisions.find(r=>r.task===task&&r.mode==='recovery-disabled');
 const fixed=firstDecisions.find(r=>r.task===task&&r.mode==='recovery-enabled');
 md+=`| ${task} | ${old.repeatedSemanticProbe?'重复原探针':'其他动作'} | ${fixed.repeatedSemanticProbe?'仍重复':'转出原探针'} | ${labels[task]} |\n`;
}
md+=`\nDNA 首轮返回的命令仅多了 \`2>&1 | cat\`，原检测把它记成新探针。这是重放发现的遗漏。当前代码将无参数 pass-through cat 和诊断重定向归入同一探针，实际过滤/变换管道仍保持不同；恢复检查点加入具体重复命令、累计次数和最后的真实回执，明确要求下一步带来不同信息。保留必要复验和全部 Solver 预算，不用停任务制造低消耗。新增两项回归检查后，本地 81 项通过。DNA 补充两臂中，关闭恢复继续原扫描；开启恢复提出读取 \`inspect.signature(oligotm.oligotm)\` 和文档。\n\n两轮合计 ${summary.paidRequests} 次真实请求、${summary.tokens.toLocaleString('en-US')} 总 Token（含缓存），按原费率估算 ${(summary.estimatedMicroCny/1e6).toFixed(6)} CNY，未知用量 ${summary.unknown}。原费率估算不等同于供应商账单。所有新命令执行数为 0，未启动 VM/新题或恢复 TB2 队列。首轮和 DNA 补测均完整记录请求预留与结算；补测使用首轮总额度的余额。\n\n原始汇总和完整提议见 verification/loop-replay-comparison.json；原始调用账本在其 provenance 指向的两个 live 目录。重放和决策数据不进入生产运行包，官方成功率仍需实际配对实验确认。\n\n## 逐轨迹摄取\n\n| 任务 | 原始回执 | 已摄取 | 恢复提交/尝试 |\n|---|---:|---:|---:|\n`;
for(const r of currentRows)md+=`| ${r.task} | ${r.originalReceipts} | ${r.archivedBodies+r.archivedReads} | ${r.recoveries.filter(x=>x.committed).length}/${r.recoveries.length} |\n`;
await writeFile(join(root,'maintenance/20261201-v05-root-cause/REPLAY-REPORT.md'),md);
console.log(JSON.stringify(summary,null,2));
