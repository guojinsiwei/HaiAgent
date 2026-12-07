"""Derive the cohort comparison and per-run audit from saved immutable receipts."""
from pathlib import Path
import collections,hashlib,json
R=Path(__file__).resolve().parent
cohort=json.loads((R/'cohort.json').read_text(encoding='utf-8'))
traces=json.loads((R/'deep-new.json').read_text(encoding='utf-8'))['trajectories']
historical=sum([json.loads((R.parents[1]/'experiments'/folder/'historical-hld.json').read_text()) for folder in ['correctness15-20261130','v05-extra15-20261201']],[])
old={r['task']:r for r in historical}
def htokens(row):return sum(row['usage'].get(k,0) for k in ['inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens'])
rows=[]
for r in cohort['rows']:
 task=r['task'];h=old[task];usage=r.get('usage',{})
 settled=sum(x.get('tokens',0) for x in usage.get('records',[]) if x.get('status')=='settled')
 trace=next((t for t in traces if '/thld-'+task+'/' in t['source']),None)
 counts=collections.Counter()
 if trace:
  for s in trace['steps']:
   a=s['args'];key=[s['tool'],a.get('command',a),a.get('workdir',a.get('cwd'))] if isinstance(a,dict) else [s['tool'],a]
   counts[json.dumps(key,sort_keys=True,ensure_ascii=False)]+=1
 row=dict(task=task,grade=r['state'].get('reward'),hld_grade=h['reward']['reward'],model_started=r['model_started'],
  tokens_settled=settled,tokens_accounted=usage.get('accountedTokens',0),unknown_requests=usage.get('unknown',0),
  hld_tokens=htokens(h),hld_unknown_requests=h['usage'].get('unknownUsageRequests',0),status=r.get('stop_reason') or r.get('method_status') or 'environment_failure',
  requests=usage.get('requests',0),tools=usage.get('tools',0),tool_receipts=len(trace['steps']) if trace else 0,
  largest_exact_repeat=counts.most_common(1)[0][1] if counts else 0,
  compaction_requests=r.get('compaction_started',0),compaction_errors=sum('error' in e['data'] for e in r.get('compaction_ends',[])),
  compaction_tokens=r.get('tokens_by_role',{}).get('compaction',0),
  source=r['state'].get('trial'),session_sha256=r.get('session_sha256'))
 rows.append(row)
paired=[r for r in rows if r['grade'] is not None]
summary=dict(tasks=len(rows),graded=len(paired),passed=sum(r['grade']=='1' for r in paired),hld_passed=sum(r['hld_grade']==1 for r in paired),
 tokens_settled=sum(r['tokens_settled'] for r in paired),tokens_accounted=sum(r['tokens_accounted'] for r in paired),
 hld_tokens=sum(r['hld_tokens'] for r in paired),hld_unknown_requests=sum(r['hld_unknown_requests'] for r in paired),unknown_requests=sum(r['unknown_requests'] for r in rows),
 compaction_requests=sum(r['compaction_requests'] for r in rows),compaction_errors=sum(r['compaction_errors'] for r in rows),
 compaction_tokens=sum(r['compaction_tokens'] for r in rows),tool_receipts=sum(r['tool_receipts'] for r in rows),
 queues_finished=all(p['finished'] and not p['progress']['active'] and not p['progress']['pending'] for p in cohort['progress']))
summary['token_increase_ratio']=summary['tokens_settled']/summary['hld_tokens']-1
summary['compaction_token_fraction']=summary['compaction_tokens']/summary['tokens_settled']
(R/'comparison.json').write_text(json.dumps(dict(summary=summary,rows=rows),ensure_ascii=False,indent=2),encoding='utf-8')
report='''# T-HLD 0.5 全轮根因核查与 0.5.1 修复

2026-12-01。本轮 30 题全部结束，两个队列 active/pending 均为空，本次没有新增模型请求或恢复队列。

29 题取得官方评分，T-HLD 成功 9/29（31.0%），同题 HLD 成功 15/29（51.7%），下降 20.7 个百分点。T-HLD 已结算总 Token 为 632,726,093，HLD 已记录总 Token 为 364,386,429，已知用量增加 73.6%。Token 口径均包含输入、输出、缓存读取及写入。T-HLD 另有两次用量未知，HLD 历史账本有 13 次用量未知；上述比例只比较已知用量，不能视为完整账单比例。T-HLD 未知请求预留原样保留，计入预留的 accountedTokens 为 634,555,163，不将预留当作已消费。第 30 题 mteb-leaderboard 在镜像准备阶段失败，零模型，未计入同题 29 题比较。

核查覆盖全部 29 条新模型轨迹、6,527 条工具回执，以及 30 条配对 HLD 原始轨迹、16,390 条原始事件。cohort.json 保存角色调用、压缩事务和评分输出；deep-new/deep-hld 保存源日志与 SHA；comparison.json 由 report.py 生成。命令重复统计使用工具名、原始命令和工作目录的精确身份，不根据描述文字合并。本报告没有把离线字符缩减当作实际 Token 节省。

## 已确认的主要浪费

全部压缩请求 1,431 次，其中 1,360 次事务报错；压缩请求已结算 198,611,831 Token，占总量 31.4%。schemelike-metacircular-eval 的 246 次压缩全部因输出上限截断失败，零有效提交，却反复携带不断增长的历史发起摘要。原配置只给摘要 2,048 输出额度，失败被上游记录后，下个求解步骤重新触发，没有有效退避。失败还会增加后续 Solver 携带的历史费用，因此不能仅用摘要本身 Token 估算全部损失。

portfolio-optimization 同一数值探针重复 576 次。此前控制器的换路提醒已真实送入 Solver，Solver 仍继续原命令。单靠提示和辅助角色无法保证换路落地。tune-mjcf 也有 119 次相同错误检查；辅助规划已经指出目标 API 使用错误，求解器仍反复访问旧属性。增加额度会继续放大这种失控。

## 当前修复及验证边界

0.5.1 将压缩输出调至 8,192；已结算的截断摘要通过本地摘录检查点兜底，原失败请求仍照常计费。其他压缩失败按 8/16/32 步退避，保留 Solver 求解机会；未知模型费用仍阻止后续请求，不重放。压缩事务、工具配对与不可变历史继续由 DSH 管理。

重复探针达到六次后申请本地上下文恢复，同一簇后续每 32 次可再次恢复；本地检查点带入原任务、最新路线、未完成要求和近期不同观察，改变当前工作上下文。工具继续可用，保持预算、任务时限、未知请求规则，不使用启发式早停。恢复是否提交单独写 recovery.jsonl，失败不能记录为成功。恢复测试使用固定适配器，只证明原生上下文事务提交、任务继续和零额外摘要调用，尚不能证明真实模型会执行正确路线。

真实 DSH 循环新增了截断摘要回退与停滞恢复回归测试。完整本地验证见 verification/offline.json。真实成功率与端到端 Token 改善仍待新的官方配对实验，当前没有改善幅度结论。

## 仍需区分的失败

headless-terminal 为 6/7 检查通过，后台命令检查连接 localhost:8000 被拒；自测遗漏异步后台行为。hf-model-inference 在解题阶段接口调用成功，评分阶段 localhost:5000 已拒绝连接；必须核验进程处置和评分生命周期，当前未声称服务保活问题修好。验收建议已增加异步返回后的行为和服务存活检查，提示改动本身不能保证通过。

pytorch-model-cli 为 5/6 检查通过，最后一项卡在评分器下载 MNIST 的 TLS EOF/404。它是实际官方 0 分，但不能据此断言模型实现退化。mteb-leaderboard 是镜像源不可用。上述环境问题未通过修改标准答案或评分断言掩盖，也未付费自动重跑。

其他性能、数值、协议实现错误仍需要官方评分验证。本轮结果足以否定“已经优化成功”的判断；离线通过不能替代修复后的真实效果。

## 逐题账目

| 任务 | T-HLD/HLD 官方成绩 | T-HLD 已结算 Token | HLD Token | T-HLD 终态 | 最多相同命令 | 压缩错误/请求 |
|---|---:|---:|---:|---|---:|---:|
'''
for r in rows:
 report+=f"| {r['task']} | {r['grade'] if r['grade'] is not None else '无评分'}/{int(r['hld_grade'])} | {r['tokens_settled']:,} | {r['hld_tokens']:,} | {r['status']} | {r['largest_exact_repeat']} | {r['compaction_errors']}/{r['compaction_requests']} |\n"
(R/'REPORT.md').write_text(report,encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False))
