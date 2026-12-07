"""Verify archived evidence and generate a full, non-selective coverage index."""
from pathlib import Path
from collections import Counter
import hashlib,json

OUT=Path(__file__).resolve().parents[1]/'verification/recent-trajectory-audit-20261202'
C=OUT/'corpus'
m=json.loads((C/'manifest.json').read_text(encoding='utf-8'))
rows=json.loads((OUT/'trial-audit.json').read_text(encoding='utf-8'))
summary=json.loads((OUT/'audit-summary.json').read_text(encoding='utf-8'))
failed=[]
for f in m['files']:
    b=(C/f['path']).read_bytes()
    if len(b)!=f['bytes'] or hashlib.sha256(b).hexdigest()!=f['sha256']:failed.append(f['path'])
assert not failed,failed
assert len(rows)==58 and sum(r['kind']=='jobs' for r in rows)==21
assert not summary['parse_errors']
assert all(r['sum_request_tokens']==r['tokens'] for r in rows if r['kind']=='jobs')
assert all(r['shared_max_inflight']<=1 for r in rows)
assert all(not r.get('active') for r in m['campaigns'])
labels={'tb2-hld-v7-cli-paired5-20261202':'paired5',
 'tb2-hld-v8-random5-20261201':'V8 首批预检',
 'tb2-hld-v8-random5-20261201-r1':'V8 random5-r1',
 'tb2-hld-v8-extra3-20261201':'V8 extra3',
 'tb2-hld-v8-recovery5-20261201':'V8 recovery5'}
lines=['# 全量轨迹覆盖索引','',
 '所有正式尝试均保留；首次失败与重跑分别列出。Token 为已知 usage，包含缓存读取；无 usage 不推定费用为零。重复回执次数仅按完整命令和 stdout/stderr/退出码/完成状态逐字相同计算，包含合理复查，且会漏掉文件改名等语义重复。','',
 '## 21 条近期正式尝试','',
 '| 批次 / 版本 | 题目 | 官方分 | 请求 | Token | 原生证据 | 相同返回重复 | Planner 失败 |',
 '|---|---|---:|---:|---:|---:|---:|---:|']
for r in rows:
    if r['kind']!='jobs':continue
    arm=('修复版' if r['arm']=='hld-new' else 'V7') if 'paired5' in r['campaign'] else 'V8'
    reward='待定' if r['reward'] is None else str(int(r['reward']))
    lines.append(f"| {labels[r['campaign']]} / {arm} | [{r['task']}](corpus/{r['relative']}/agent/live/dsh.jsonl) | {reward} | {r['requests']} | {r['tokens']:,} | {r['native_outcomes']} | {r['repeated_identical_return_executions']} | {r['event_counts'].get('semantic_plan_failed',0)} |")
lines+=['','## 29 条预检记录','','空提交评分 0 且没有异常代表预检闭环通过，不计作算法解题失败。','',
 '| 批次 | 题目 / 试次 | 结果 |','|---|---|---|']
for r in rows:
    if r['kind']!='preflight':continue
    e=r['native_exception'] or {}
    status=(str(e.get('exception_type',''))+': '+str(e.get('exception_message',''))).replace('|','/') if e else '通过'
    lines.append(f"| {labels[r['campaign']]} | [{r['remote_trial'].split('/')[-1]}](corpus/{r['relative']}/result.json) | {status} |")
lines+=['','## 8 条历史 V7 参考','','仅提供轨迹机制与历史结果参照，不与不同预算和时点的新批次混算为同配置性能对照。','',
 '| 题目 | 官方分 | 请求 | Token | 原生证据 |','|---|---:|---:|---:|---:|']
for r in rows:
    if r['kind']!='historical_reference':continue
    lines.append(f"| [{r['task']}](corpus/{r['relative']}/agent/live/dsh.jsonl) | {r['reward']} | {r['requests']} | {r['tokens']:,} | {r['native_outcomes']} |")
lines+=['','## 附加验收材料','','原 paid-critic.json 六条、paid-hook.json 一条均复核，仅为小型验收探针，不计作 TB2 题目。原 offline-repair-20261202/acceptance.json 的19条验收与 suite-comparison.json 同基线34失败也已经复核。没有再次执行付费探针。','']
(OUT/'coverage.md').write_text('\n'.join(lines),encoding='utf-8')
proof={'source_file_hashes_verified':len(m['files']),'hash_failures':failed,'all_trials_indexed':len(rows),
 'jsonl_parse_errors':summary['parse_errors'],'all_21_job_request_usage_matches_final_state':True,
 'role_usage_assignment_single_inflight_verified':True,'all_five_campaigns_inactive_at_snapshot':True,
 'paid_model_calls_added_by_audit':0,'historical_commands_replayed':0,'product_source_edited':False,
 'known_total_tokens_all_recent_attempts':summary['jobs_tokens'],
 'unknown_usage_requests_all_recent_attempts':summary['jobs_unknown_usage'],
 'report_dependencies_exist':all((OUT/n).exists() for n in ['semantic-source-audit.md','critic-context-findings.txt','v8-audit.md','trial-audit.json','audit-summary.json'])}
assert proof['report_dependencies_exist']
(OUT/'AUDIT-VERIFY.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(proof,ensure_ascii=False))
