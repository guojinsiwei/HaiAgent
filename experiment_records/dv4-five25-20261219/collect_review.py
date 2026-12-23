"""Read-only. Run with the batch's five/venv/bin/python from the surf3 batch directory.
Writes aggregate counters to stdout; no prompts, code, output or model response text.
"""
import time,os,json,collections,datetime
from report import report,logs,root,get
from collections import Counter
r=report()
def rows():
 for x in r['rows']:
  a=root/'runs'/x['job']/'parent/audit'
  ev=[e for f in (a/'kz').glob('*.jsonl') for e in logs(f)]
  yield x,a,ev
import ctypes as ct,hashlib
zlib=ct.CDLL('libzstd.so.1');zlib.ZSTD_decompress.restype=ct.c_size_t
def repeats(a,tools):
 f=next((a/'home').rglob('*.zstd'),None)
 if f is None:return {}
 raw=f.read_bytes()
 buf=ct.create_string_buffer(64000000)
 n=zlib.ZSTD_decompress(buf,len(buf),raw,len(raw))
 assert n<len(buf)
 which={v['callId']:v['tool'] for v in tools if v.get('tool') in ('read','kz_history') and v['type']=='tool_call'}
 seen=set();stats=Counter()
 for line in buf.raw[:n].splitlines():
  if not line:continue
  x=json.loads(line)
  if x['type']!='tool/result':continue
  m=x['data']['message'];t=which.get(m['toolCallId'])
  if not t:continue
  kind=x['surfaceOp']['op'] if type(x.get('surfaceOp'))==dict else str(x.get('surfaceOp'))
  if kind!='append':continue
  stats[t]+=1
  value=m['content'][0].get('text','') if type(m['content'])==list else str(m['content'])
  if t=='read' and not value.startswith('<path>'):continue
  if (t,value) in seen:stats[t+'_repeat']+=1
  seen.add((t,value))
 return stats
out=[]
for x,a,ev in rows():
 def events(name):return [e for e in ev if e['event']==name]
 pe=logs(a/'provider-events.jsonl')
 req={e['lease']:e for e in pe if e['event']=='request'}
 ss={e['lease']:e for e in pe if e['event']=='settlement_accepted'}
 if x['score'] is not None:assert set(req)==set(ss) and sum(z['tokens'] for z in ss.values())==x['tokens']
 roles=Counter();cc=Counter();use=Counter()
 actions=logs(a/'dsh.jsonl')
 def epoch(e):return datetime.datetime.fromisoformat(e['time'].replace('Z','+00:00')).timestamp()
 cut=min((epoch(e) for e in events('completion_intent')),default=float('inf'))
 after=Counter()
 for k,b in ss.items():
  role=req[k]['role'];roles[role]+=b['tokens'];cc[role]+=1;use.update(b['usage'])
  if req[k]['time']>=cut:after[role]+=b['tokens']
 st=get(next((a/'kz').glob('*.json')))['full']
 g=st['subgoals']['items']
 goals=Counter(z['status'] for z in g.values())
 starts=[j for e in events('planner_goal_binding') for j in e['registered']]
 checks=[e['kind'] for e in events('semantic_route_execution')]
 switches=[]
 for i,e in enumerate(ev):
  if e['event']=='semantic_route_switched':
   act=[]
   for u in ev[i+1:]:
    if u['event']=='semantic_route_switched':break
    if u['event']=='semantic_route_execution':act.append(u['kind'])
   switches.append([e['trigger']['kind'],act[:4]])
 z=repeats(a,actions) if x['state']=='scored' else {}
 patch=a/'model.patch'
 out.append(dict(id=x['id'],job=x['job'],benchmark=x['benchmark'],score=x['score'],state=x['state'],tokens=x['tokens'],roles=roles,calls=cc,usage=use,after=after,post=sum(after.values()),goals=goals,goal_count=len(g),goal_checked=sum(bool(j.get('public_check')) for j in starts),final_bindings=sum(bool(v['definition'].get('verification')) for v in g.values()),goal_observations=sum(v['checks'] for v in g.values()),goal_revisions=sum(v['revision']>1 for v in g.values()),focus=[e['active'] for e in events('subgoal_focus_changed')],goal_candidates=len(events('subgoal_verification_candidates')),intents=len(events('completion_intent')),reviewed=len(events('critic_review')),accepted=[e['accepted'] for e in events('critic_review')],advice=Counter(e['reason'] for e in events('completion_advisory')),unavailable=len(events('critic_checks_unavailable')),plans=len(events('critic_plan_registered')),followup=len(events('critic_plan_needs_followup')),switches=switches,read_stats=z,monitor=Counter(e['review']['verdict'] for e in events('monitor_review')),exec=Counter(checks),repeat=sum(e['repeat'] for e in events('semantic_route_execution')),tools=Counter(i['tool'] for i in actions if i['type']=='tool_call'),patch=patch.stat().st_size if patch.exists() else None,changed_tests=len(events('changed_public_checks')),failed_plan=len(events('semantic_plan_failed'))))
print(json.dumps(dict(time=r['time'],rows=out,interrupted=r['interruptions'],model=r['brief']['delta_v4']['versions'])))
