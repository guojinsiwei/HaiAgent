"""Render the last exported summary. Does not modify the running batch."""
import json
from pathlib import Path
from datetime import datetime,timezone,timedelta
from collections import defaultdict
import sys
from statistics import median
base=Path(__file__).resolve().parent
src=Path(sys.argv[1]) if len(sys.argv)>1 else base/'progress.json'
data=json.loads(src.read_bytes())
local=datetime.fromtimestamp(data['at'],timezone(timedelta(hours=8)))
rows=data['rows']
taskmap=defaultdict(dict)
for row in rows: taskmap[row['task']][row['arm']]=row
ARMS=('delta','r43')
def num(n):
    return f'{n:,}' if n is not None else '—'
def diff(a,b):
    if not a or b is None:return '—'
    return f'{100*(b-a)/a:+.1f}%'
def outcome(r):
    return ('通过' if r['score'] else '未通过') if r.get('score') is not None else {'grading':'评分中','preparing':'准备中','interrupted':'工程中断','solving':'求解中','extracting':'提取补丁'}.get(r.get('phase'),'排队')
def verdict(r):
    if not r:return '—'
    v=r['last_critic_accepted']
    if v is None:return '无裁决' if r['score'] is not None else '待定'
    return '放行' if v else '未放行'
def rate(x):
    return f"{x['passed']}/{x['scored']} ({100*x['success_rate']:.1f}%)" if x['scored'] else '—'
def render():
    out=[]
    w=out.append
    w('# SWE-Verified 冻结 Delta 与 R4.3')
    w('')
    w(f'北京时间 {local:%Y-%m-%d %H:%M:%S} 的服务器快照。共 12 对，已有 {len(data["paired_tasks"])} 对出分，其中 {len(data["joint_tasks"])} 对共同通过。')
    w('')
    w('| 统计口径 | 冻结 Delta | R4.3 | R4.3 相对变化 |')
    w('|---|---:|---:|---:|')
    da,db=[data['paired'][a] for a in ARMS]
    w('| 同题成功率 | '+rate(da)+' | '+rate(db)+' | '+(f"{100*(db['success_rate']-da['success_rate']):+.1f} 个百分点" if da['scored'] else '—')+' |')
    for group,name,key in [('paired','配对题 Token','tokens'),('joint','共同通过题 Token','tokens'),('arms','所有尝试已结算 Token','known_tokens_all_attempts')]:
        a,b=[data[group][k][key] for k in ARMS]
        w(f'| {name} | {num(a)} | {num(b)} | {diff(a,b) if group!="arms" else "—"} |')
    w('')
    w('成功率只统计双方已有官方成绩的题目，排队、求解、评分和工程中断均不折算为零分。在途用量仅包含宿主与执行端均结算的请求。')
    w('')
    for arm,name in zip(ARMS,('冻结 Delta','R4.3')):
        ar=data['arms'][arm]
        w(f"- {name} 已出分 {ar['scored']}/12，通过 {ar['passed']}，求解中 {sum(r['phase']=='solving' for r in rows if r['arm']==arm)}，工程中断 {sum(r['phase']=='interrupted' for r in rows if r['arm']==arm)}。")
    w('')
    match=[[taskmap[t][k] for k in ARMS] for t in data['paired_tasks']]
    if match:
        win=lambda i: sum(pair[i]['score']>pair[1-i]['score'] for pair in match)
        w(f"仅冻结 Delta 通过 {win(0)} 题，仅 R4.3 通过 {win(1)} 题，双方都未通过 {sum(not (a['score'] or b['score']) for a,b in match)} 题。")
        w('')
    if match and all(r['reconciled'] for pair in match for r in pair):
        w('| 配对题用量 | 冻结 Delta | R4.3 | R4.3 相对变化 |')
        w('|---|---:|---:|---:|')
        for key,name in [('input_tokens','非缓存输入'),('cache_read_input_tokens','缓存读取'),('cache_creation_input_tokens','缓存写入'),('output_tokens','生成输出')]:
            a,b=[sum(pair[i]['usage'][key] for pair in match) for i in (0,1)]
            w(f'| {name} | {num(a)} | {num(b)} | {diff(a,b)} |')
        for key,name in [('requests','模型请求次数'),('tokens','单题 Token 中位数')]:
            a,b=[(median if key=='tokens' else sum)(pair[i][key] for pair in match) for i in (0,1)]
            w(f'| {name} | {num(a)} | {num(b)} | {diff(a,b)} |')
        w('')
        solved=[(a,b) for a,b in match if a['score'] and b['score']]
        if solved:
            cheaper=sum(b['tokens']<a['tokens'] for a,b in solved)
            w(f"在 {len(solved)} 道共同通过题中，R4.3 用量更少的有 {cheaper} 道。")
            w('')
    w('## 逐题成绩')
    w('')
    w('| 题目 | Delta | R4.3 | Delta Token | R4.3 Token | Delta 复核 | R4.3 复核 |')
    w('|---|---|---|---:|---:|---|---|')
    for item in json.loads((base/'selection.json').read_bytes()):
        t=item['task']
        a,b=[taskmap[t].get(k,{}) for k in ARMS]
        w(f"| {t} | {outcome(a)} | {outcome(b)} | {num(a.get('tokens'))} | {num(b.get('tokens'))} | {verdict(a)} | {verdict(b)} |")
    w('')
    w('## 已配对任务的机制记录')
    w('')
    w('| 事件或用量 | 冻结 Delta | R4.3 |')
    w('|---|---:|---:|')
    if data['paired_tasks']:
        for k,name in [('context_refreshes','上下文刷新'),('history_reads','历史回执读取'),('planner_starts','语义规划启动'),('plan_accepted','采纳的语义计划'),('route_candidates','候选路线'),('route_switches','实际换路'),('monitor_reviews','Monitor 复核'),('monitor_stalls','Monitor 判断停滞'),('monitor_switches','由停滞触发的换路'),('critic_checks_executed','Critic 实际检查'),('critic_verdicts','Critic 裁决'),('critic_unavailable_rounds','检查不可用轮次'),('evo_interventions','自进化策略干预')]:
            values=[s['mechanisms'].get(k,0) for s in [da,db]]
            if k in ['evo_interventions']:values[0]='—'
            if k.startswith('monitor'):values[1]='关闭'
            w(f'| {name} | {values[0]} | {values[1]} |')
        for name,k in [('最终放行题数','last_critic_accepted'),('放行但官方判零','accepted_official_zero'),('未形成裁决','no_critic_verdict')]:
            w(f'| {name} | {da[k]} | {db[k]} |')
        for key,label in [('route_choices','选路次数'),('route_complete','完整路线观测'),('critic_checks_available','有可用结果的检查'),('critic_checks_passed','检查通过'),('critic_pairs_passed','主检查和对照均满足条件'),('critic_counterexamples_queued','反例入队'),('counterexample_switches','反例触发的换路'),('critic_protocol_errors','复核协议异常')]:
            vals=[x['mechanisms'].get(key,0) for x in (da,db)]
            if key in ('critic_pairs_passed','critic_counterexamples_queued','counterexample_switches'):vals[0]='—'
            w(f'| {label} | {vals[0]} | {vals[1]} |')
        for key,label in [('route_switches','发生换路的题数'),('critic_verdicts','形成裁决的题数'),('critic_counterexamples_queued','有反例入队的题数')]:
            vals=[sum(bool(p[i]['mechanisms'].get(key)) for p in match) for i in (0,1)]
            if key=='critic_counterexamples_queued':vals[0]='—'
            w(f'| {label} | {vals[0]} | {vals[1]} |')
        vals=[sum(p[i]['last_critic_accepted'] is False and p[i]['score']==1 for p in match) for i in (0,1)]
        w(f'| 未获放行但官方通过 | {vals[0]} | {vals[1]} |')
        for role in sorted(set(da['roles'])|set(db['roles'])):
            values=[s['roles'].get(role,{}).get('tokens',0) for s in (da,db)]
            w(f'| {role} Token | {values[0]:,} | {values[1]:,} |')
    w('')
    w('同一题可能多次复核。放行取最后一条明确的 Critic 裁决。事件记录反映机制实际运行情况，单项贡献还需受控消融。R4.3 使用未载入进化规则的初始策略。')
    w('复核建议和最终提交可能对应不同版本的补丁。冻结 Delta 未单列反例回传和成对检查事件，表中用横线标记。')
    w('')
    detailfile=base/'details.json'
    detail={(r['task'],r['arm']):r for r in json.loads(detailfile.read_bytes())} if detailfile.is_file() else {}
    def record(r):
        return detail.get((r['task'],r['arm']),{})
    if match and all(record(r).get('tokens')==r['tokens'] and record(r).get('score')==r['score'] for pair in match for r in pair):
        w('## 从选路到实际执行')
        w('')
        w('换路后若在再次选路之前出现指向该路线的工具动作，就记一次跟进。配对证据达标要求主检查和对照的结果可归因且被明确引用。该指标与全部需求得到验证分开统计。')
        w('')
        w('| 配对题上的行为 | 冻结 Delta | R4.3 |')
        w('|---|---:|---:|')
        for name,key in [('换路后有工具动作','switch_followed_by_action'),('反例触发换路后有工具动作','counterexample_switch_followed_by_action'),('对照复核轮次','contrasts'),('两条证据达标轮次','paired_checks'),('模型建议放行轮次','model_accepts'),('控制器最终放行轮次','controller_accepts'),('自首次 Critic 请求起的总 Token','from_first_review_tokens'),('其中其他角色 Token','noncritic_from_first_review_tokens')]:
            vals=[num(sum(record(p[i])['counts'].get(key,0) for p in match)) for i in (0,1)]
            if key in ('counterexample_switch_followed_by_action','contrasts','paired_checks'):vals[0]='—'
            w(f'| {name} | {vals[0]} | {vals[1]} |')
        vals=[sum(bool(record(p[i])['advisory_reason']) for p in match) for i in (0,1)]
        w(f'| 未通过公开验收、按原状态提交的题数 | {vals[0]} | {vals[1]} |')
        w('')
        w('首次 Critic 请求以后的用量包含继续解题、规划和复核，仅按时间划分。Critic 自身用量见上表。')
        w('')
        w('| 题号 | 换路后跟进 / 换路 | 复核轮次 | Critic Token | 官方目标测试通过数 / 总数 | 回归失败数 |')
        w('|---|---:|---:|---:|---:|---:|')
        w('| 每格按 Delta · R4.3 排列 | | | | | |')
        for p in match:
            def combine(func):
                return ' · '.join(str(func(r)) for r in p)
            def ratio(r):
                tests=record(r)['tests']['FAIL_TO_PASS']
                return f"{tests[0]}/{sum(tests)}"
            def acted(r):
                return f"{record(r)['counts'].get('switch_followed_by_action',0)}/{r['mechanisms']['route_switches']}"
            fields=[p[0]['task'],combine(acted),combine(lambda r:r['mechanisms']['critic_verdicts']),combine(lambda r:num(r['roles'].get('critic',{}).get('tokens',0))),combine(ratio),combine(lambda r:record(r)['tests']['PASS_TO_PASS'][1])]
            w('| '+' | '.join(fields)+' |')
        w('')
    w('## 请求与版本')
    w('')
    for k in ARMS:
        x=data['arms'][k]
        w(f"- {k} 已结算 {x['settled']}/{x['requests']} 次物理请求。")
        for v in x['versions']:
            w(f"  - {v['count']} 次，{v['endpoint']}，请求 {v['requested']}，返回 {v['returned'] or '暂无返回记录'}，{v['disclosure']}，快照 {v['snapshot'] or '未提供'}，指纹 {v['fingerprint'] or '未提供'}。")
    w('')
    w('详见[实验设计](实验说明.md)及[原始汇总](progress.json)。')
    (base/'实验结果.md').write_text('\n'.join(out)+'\n',encoding='utf8')
if __name__=='__main__':render()
