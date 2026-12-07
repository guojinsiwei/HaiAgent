from pathlib import Path
import json,collections,datetime,statistics
R=Path(__file__).resolve().parent
D=json.loads((R/'source.json').read_text(encoding='utf-8-sig'))
A=json.loads((R.parent/'hld-recuris-mechanisms-20261022/audit-results.json').read_text(encoding='utf-8'))
CONFIG={
 'TB2.0-89':(['tb2-hld-recuris50-20261020','tb2-hld-recuris39-20261021','tb2-hld-recuris39-repair4-20261021','tb2-hld-polyglot-repair5-20261021'],['TB2-50','TB2-39']),
 'AppWorld-history30':(['appworld-three-arm30-20261018'],['AppWorld-history30']),
 'AppWorld-new70':(['appworld-hld-recuris70-20261020'],['AppWorld-70']),
 'SWEPro-15':(['swepro-hld-recuris15-20261019'],['SWEPro-15']),
 'TB4-7':(['tb4-hld-recuris7-20261019'],['TB4-7']),
 'ALFWorld-80':(['alfworld-hld-recuris-20261022'],['ALFWorld-80']),
}
def arm(job):
 if job.startswith('recuris--') or '-recuris' in job:return 'recuris'
 if job.startswith('hld--') or '-hld' in job:return 'hld'
 return None
def ts(x):
 if isinstance(x,(float,int)):return x
 if not x:return None
 try:return datetime.datetime.fromisoformat(x.replace('Z','+00:00')).timestamp()
 except ValueError:return None
def bounds(j,health):
 # Model+tool activity is uniform across harnesses, excludes grading/setup.
 live=[]
 for l in j['logs']:
  values=[l.get(k) for k in ['shared.jsonl','route.jsonl'] if l.get(k)]
  starts=[ts(x['first']) for x in values if x.get('first')];ends=[ts(x['last']) for x in values if x.get('last')]
  if starts and ends:live.append((min(starts),max(ends)))
 full=[]
 s=j['summary']
 if s and ts(s.get('started')) and ts(s.get('ended')):full.append((ts(s['started']),ts(s['ended'])))
 for t in j['trials']:
  if ts(t.get('started_at')) and ts(t.get('finished_at')):full.append((ts(t['started_at']),ts(t['finished_at'])))
 if not full:
  rows=health.get('rows',{})
  row=rows.get(j['name'],{}) if isinstance(rows,dict) else next((x for x in rows if x.get('job')==j['name']),{})
  if ts(row.get('started')) and ts(row.get('finished')):full.append((ts(row['started']),ts(row['finished'])))
 return live,full
O={'source_checked_utc':D['checked_utc'],'groups':{},'job_costs':[],'job_times':[]}
for group,(roots,groups) in CONFIG.items():
 selected=[r for r in A['records'] if r['group'] in groups]
 O['groups'][group]={}
 for a in ['hld','recuris']:
  rows=[r for r in selected if r['arm']==a];n=len(rows);passed=sum(r['score']==1 for r in rows)
  calls=[];jobs=[];seen=set()
  for rn in roots:
   r=D['roots'][rn]
   for ledger in r['ledgers']:
    for c in ledger['calls']:
     if arm(c['job'])!=a:continue
     key=(ledger['realpath'],c['id'])
     assert key not in seen;seen.add(key);calls.append(c)
   for j in r['jobs']:
    if arm(j['name'])!=a:continue
    live,full=bounds(j,r['health']);x={'root':rn,'job':j['name'],'live':live,'full':full,'group':group,'arm':a}
    jobs.append(x);O['job_times'].append(x)
  settled=sum(c['actual'] for c in calls if c['state']=='settled')/1e6
  uncertain=sum(c['reserved'] for c in calls if c['state']!='settled')/1e6
  byjob=collections.defaultdict(list)
  for c in calls:byjob[c['job']].append(c)
  for job,cs in byjob.items():O['job_costs'].append({'group':group,'arm':a,'job':job,'settled':sum(c['actual'] or 0 for c in cs)/1e6,'unsettled_cap':sum(c['reserved'] for c in cs if c['state']!='settled')/1e6,'calls':len(cs),'first':min(c['created'] for c in cs),'last':max(c['created'] for c in cs)})
  live=[v for j in jobs for v in j['live']];full=[v for j in jobs for v in j['full']]
  g={'n':n,'passed':passed,'settled_cny':settled,'unsettled_cap_cny':uncertain,'cost_range':[settled,settled+uncertain],'mean_cost_range':[settled/n,(settled+uncertain)/n],'per_success_range':[settled/passed,(settled+uncertain)/passed] if passed else None,'calls_by_state':dict(collections.Counter(c['state'] for c in calls)),'ledger_jobs':len(byjob),'timing_jobs':len(jobs),'live_timed_jobs':sum(bool(j['live']) for j in jobs),'full_timed_jobs':sum(bool(j['full']) for j in jobs),'live_hours':sum(e-s for s,e in live)/3600,'full_hours':sum(e-s for s,e in full)/3600,'campaign_span_hours':(max(e for s,e in full)-min(s for s,e in full))/3600 if full else None,'first':min(s for s,e in full) if full else None,'last':max(e for s,e in full) if full else None}
  O['groups'][group][a]=g
# Independent HLD version experiments and cancelled rerun never enter main comparisons.
O['supplementary']={}
for rn in ['tb2-hld-old-new10-20261019','swepro-hld-ab5-20261020','tb2-hld-mechanism-ab10-20261022','tb2-budget-double10-20261022']:
 r=D['roots'][rn];h=r['health'];rawrows=h.get('rows',[])
 rows=[dict(v,job=k) for k,v in rawrows.items()] if isinstance(rawrows,dict) else rawrows
 labels={x['job']:x['arm'] for x in rows};details={}
 for label in sorted(set(labels.values())):
  cs=[c for ledger in r['ledgers'] for c in ledger['calls'] if labels.get(c['job'])==label]
  rr=[x for x in rows if x['arm']==label];passed=sum((x.get('result') or {}).get('reward',x.get('reward'))==1 for x in rr)
  low=sum(c['actual'] or 0 for c in cs)/1e6;high=low+sum(c['reserved'] for c in cs if c['state']!='settled')/1e6
  jobs=[j for j in r['jobs'] if labels.get(j['name'])==label]
  intervals=[v for j in jobs for v in bounds(j,h)[0]]
  details[label]={'planned':len(rr),'started':len({c['job'] for c in cs}),'passed':passed,'state':h.get('state'),'cost_range':[low,high],'mean_per_planned':[low/len(rr),high/len(rr)],'per_success':[low/passed,high/passed] if passed else None,'live_hours':sum(e-s for s,e in intervals)/3600}
 O['supplementary'][rn]=details
O['combined_appworld100']={}
for a in ['hld','recuris']:
 gs=[O['groups'][k][a] for k in ['AppWorld-history30','AppWorld-new70']];n=sum(g['n'] for g in gs);passed=sum(g['passed'] for g in gs)
 lo=sum(g['settled_cny'] for g in gs);hi=lo+sum(g['unsettled_cap_cny'] for g in gs)
 O['combined_appworld100'][a]={'n':n,'passed':passed,'cost_range':[lo,hi],'mean_cost_range':[lo/n,hi/n],'per_success_range':[lo/passed,hi/passed],'live_hours':sum(g['live_hours'] for g in gs),'full_hours':sum(g['full_hours'] for g in gs)}
(R/'analysis.json').write_text(json.dumps(O,ensure_ascii=False,indent=2),encoding='utf-8')
for group,arms in O['groups'].items():
 print(group)
 for a,g in arms.items():print(a,json.dumps(g,ensure_ascii=False))

def money(pair):
 if pair is None:return '无通过题，无法计算'
 return f'{pair[0]:.2f}' if pair[0]==pair[1] else f'{pair[0]:.2f}–{pair[1]:.2f}'
lines=['HLD / Recuris 完整费用账本审计','2026-10-22；只读审计，新增模型实验调用0。',
 '金额单位：人民币元。全部为实验网关按历史峰值单价计算的估算，不能等同TaoToken套餐Credits实际账单或服务器费用。',
 '计价来源：各轮冻结budget-profile；输入2、缓存输入0.04、输出8元/百万token。直接读取spending.sqlite calls.actual，不按主角色筛选。',
 '范围：原对比轮次全部账本请求，包括主解题器、辅助角色、压缩、失败调用中有用量的部分、工程补跑和历史机制修复补跑。',
 '按真实job编号识别HLD/Recuris；AppWorld共享kz计费标签不能用arm列直接分组。其他KZDSH/纯DSH组排除。',
 '每题费用=总费用/独立题数；每道通过题成本=全部题目总费用/有效通过数。失败题费用包含在分子。',
 '区间下界=已结算估算额，上界=下界+reserved/unknown预留上限；预留不等同真实消费。未结算不能当零。',
 '结果分母：使用既有有效attempt选取；历史AppWorld30为多版本修复累计，不能作为单一冻结版的公平对比。',
 'TB2 Recuris缺1题正式评分、TB4 Recuris缺1题评分；固定分母计0次通过，费用照计。',
 '今天取消的双预算重跑和HLD自身新旧对照单独列附录，未混入主对比。',
 '', '一、费用（包括该轮全部补跑开销）',
 '实验 | 方法 | 通过/题数 | 总费用区间 | 平均每题费用 | 每道通过题成本']
for name,arms in O['groups'].items():
 for a,g in arms.items():lines.append(f"{name} | {a} | {g['passed']}/{g['n']} | {money(g['cost_range'])} | {money(g['mean_cost_range'])} | {money(g['per_success_range'])}")
lines+=['','AppWorld混合100题（与前述30+70有包含关系，禁止重复加总）：']
for a,g in O['combined_appworld100'].items():lines.append(f"{a} {g['passed']}/{g['n']}: 总费用{money(g['cost_range'])}，每题{money(g['mean_cost_range'])}，每通过题{money(g['per_success_range'])}")
lines+=['','二、时间（小时）',
 '累计解题活动：逐attempt的shared/route日志首末时间跨度相加，覆盖主解题、辅助模型、工具与其中等待；不含前置镜像准备、独立评分及队列等待。',
 '已记录任务累计时间：逐attempt result.json的started_at到finished_at，或App/ALF summary.started到ended，SWE health.started到finished，相加。包含该条任务记录内的准备和评分。',
 '独立恢复评分/额外环境预检未必落在原任务起止内，因此任务累计时间不宣称覆盖全部服务器维护工时。不同benchmark计时入口有差异，只做同一benchmark内比较。',
 '记录窗口跨度：该方法最早任务开始到最晚任务结束，包含中间排队/暂停；并发与调度不同，不能直接解释为算法速度。',
 '实验 | 方法 | 累计解题活动 | 已记录任务累计时间 | 记录窗口跨度 | 有起止记录attempt数']
for name,arms in O['groups'].items():
 for a,g in arms.items():lines.append(f"{name} | {a} | {g['live_hours']:.2f} | {g['full_hours']:.2f} | {g['campaign_span_hours']:.2f} | {g['full_timed_jobs']}/{g['timing_jobs']}")
lines+=['','三、未结算覆盖','实验 | 方法 | settled请求数 | unknown请求数 | reserved请求数 | 额外保守上界']
for name,arms in O['groups'].items():
 for a,g in arms.items():
  c=g['calls_by_state'];lines.append(f"{name} | {a} | {c.get('settled',0)} | {c.get('unknown',0)} | {c.get('reserved',0)} | {g['unsettled_cap_cny']:.6f}")
lines+=['','四、独立新旧HLD实验及已取消双预算重跑（单列，不加入主对比）']
for name,arms in O['supplementary'].items():
 for a,g in arms.items():lines.append(f"{name} / {a}: 计划{g['planned']}、已调用{g['started']}题，通过{g['passed']}，费用{money(g['cost_range'])}，解题活动{g['live_hours']:.2f}小时，状态{g['state']}")
lines+=['','可复核文件：source.json（原始账本调用及时间元数据）；analysis.json（分组及逐job费用）；collect.py（只读服务器采集）；analyze.py（计算过程）。',
 '关键结论：TB2、AppWorld新增70、SWE-Pro、TB4的HLD费用均高于Recuris，即使按Recuris未结算上界仍成立。ALFWorld区间重叠，当前账本不能确定费用优势。']
(R/'REPORT.txt').write_text('\n'.join(lines),encoding='utf-8')
