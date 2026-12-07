"""Read-only inventory and audit of every persisted THLD trajectory.

The scanner runs remotely through SSH, emits one compact record per agent/thld
directory, and deduplicates migrated copies by session id plus immutable session
bytes.  It never starts a benchmark, model request, container, or coordinator.
"""

from __future__ import annotations

import base64
import collections
import hashlib
import json
import statistics
import subprocess
import sys
from pathlib import Path


REMOTE_SCANNER = r'''
from pathlib import Path
import collections, hashlib, json, sys

roots = [Path(x) for x in json.loads(sys.argv[1])]

def read_json(path):
    try:
        return json.loads(path.read_text())
    except Exception:
        return None

def read_jsonl(path, errors):
    rows=[]
    if not path.exists(): return rows
    try:
        for number,line in enumerate(path.open(errors='replace'),1):
            if not line.strip(): continue
            try: rows.append(json.loads(line))
            except Exception as exc: errors.append('%s:%s:%s' % (path,number,type(exc).__name__))
    except Exception as exc: errors.append('%s:%s' % (path,type(exc).__name__))
    return rows

def sha(path):
    h=hashlib.sha256()
    try:
        with path.open('rb') as f:
            while True:
                block=f.read(1024*1024)
                if not block: break
                h.update(block)
        return h.hexdigest()
    except Exception:
        return None

def reward_of(trial, root):
    if root.name.startswith('thld-longcli3'):
        grade=read_json(root/'grades'/trial.name/'result.json') or {}
        if grade.get('grading_state')=='complete' and isinstance(grade.get('official_success'),bool):
            return int(grade['official_success']),str(root/'grades'/trial.name/'result.json')
    candidates=[]
    try:
        for p in trial.rglob('reward.txt'):
            rel=str(p.relative_to(trial))
            rank=(0 if 'verifier' in rel.split('/') else 1, len(p.parts), rel)
            candidates.append((rank,p))
    except Exception:
        return None,None
    for _,p in sorted(candidates):
        try:
            value=float(p.read_text().strip())
            if value in (0.0,1.0): return int(value),str(p)
        except Exception: pass
    return None,None

records=[]; errors=[]
for root in roots:
    if not root.exists():
        errors.append('missing-root:'+str(root)); continue
    dirs=set()
    try:
        for name in ('requests.jsonl','events.jsonl','result.json','run.json'):
            for p in root.rglob(name):
                if p.parent.name=='thld' and p.parent.parent.name=='agent': dirs.add(p.parent)
                elif p.parent.name=='result' and p.parent.parent.name=='run' and p.parent.parent.parent.parent.name=='jobs':
                    dirs.add(p.parent)
                elif p.parent.name=='result' and list(p.parent.glob('sessions/*/*/session.v4.jsonl')):
                    dirs.add(p.parent)
    except Exception as exc: errors.append('walk:%s:%s' % (root,type(exc).__name__))
    for td in sorted(dirs):
        if td.name=='thld' and td.parent.name=='agent':
            trial=td.parent.parent
            task=trial.name.split('__',1)[0]
        else:
            if td.parent.name=='run': trial=td.parent.parent
            else: trial=td.parent
            task=trial.name[6:] if trial.name.startswith('thld--') else trial.name
        req=read_jsonl(td/'requests.jsonl',errors)
        ev=read_jsonl(td/'events.jsonl',errors)
        tools=read_jsonl(td/'tools.jsonl',errors)
        result=read_json(td/'result.json') or {}
        config=read_json(td/'effective-config.json') or {}
        session_files=sorted(td.glob('sessions/*/*/session.v4.jsonl'))
        session_file=session_files[0] if session_files else None
        session_id=result.get('sessionId')
        session_rows=[]
        if session_file:
            session_rows=read_jsonl(session_file,errors)
            if not session_id and session_rows and session_rows[0].get('type')=='session':
                session_id=session_rows[0].get('id')
        settled={}
        for row in req:
            rid=row.get('id')
            if rid and row.get('event')=='settled': settled[rid]=row
        # Some early logs have a single final row without an event marker.
        if not settled:
            for row in req:
                rid=row.get('id')
                if rid and row.get('status') in ('settled','unknown'): settled[rid]=row
        usage={k:0 for k in ('inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens')}
        roles=collections.Counter(); unknown=0; reserved=0
        for row in settled.values():
            roles[row.get('role') or 'unknown']+=1
            u=row.get('usage') or {}
            for k in usage: usage[k]+=int(u.get(k,0) or 0)
            if row.get('status')=='unknown': unknown+=1; reserved+=int(row.get('reservedTokens',0) or 0)
        token_total=sum(usage.values())+reserved
        et=collections.Counter(x.get('type') for x in ev)
        protocol=collections.Counter(x.get('error') for x in ev if x.get('type')=='protocol_error')
        observations=[x for x in ev if x.get('type')=='observation']
        evidence_ids=[x.get('id') for x in observations if x.get('id')]
        tool_calls=[]; compactions=0
        for x in session_rows:
            typ=x.get('type')
            if typ=='compaction/start': compactions+=1
            if typ=='tool/call':
                d=x.get('data') or {}; name=d.get('name'); arg=d.get('arguments')
                try: arg=json.loads(arg) if isinstance(arg,str) else (arg or {})
                except Exception: arg={}
                command=arg.get('command') if isinstance(arg,dict) else None
                tool_calls.append((name,command))
        exact=collections.Counter((n,c) for n,c in tool_calls if c is not None)
        reward,reward_path=reward_of(trial,root)
        policy_ids=[x.get('policyId') for x in ev if x.get('type')=='policy_activated' and x.get('policyId')]
        controller=result.get('controller') or {}
        limits=config.get('limits') or {}
        records.append({
          'host':sys.argv[2], 'root':str(root), 'trial':str(trial),
          'task':task, 'session_id':session_id,
          'session_sha256':sha(session_file) if session_file else None,
          'requests_sha256':sha(td/'requests.jsonl') if (td/'requests.jsonl').exists() else None,
          'request_count':len(settled), 'unknown_requests':unknown, 'roles':dict(roles),
          'usage':usage, 'tokens':token_total, 'result_status':result.get('status'),
          'result_error':result.get('error'), 'controller_state':controller.get('state'),
          'controller_protocol_errors':controller.get('protocolErrors'),
          'reward':reward, 'reward_path':reward_path,
          'policy_id':controller.get('policyId') or (policy_ids[-1] if policy_ids else None),
          'events':dict(et), 'protocol_errors':dict(protocol),
          'observations':len(observations),
          'failed_observations':sum(bool(x.get('failed')) for x in observations),
          'raw_chars':sum(int(x.get('rawChars',0) or 0) for x in observations),
          'shown_chars':sum(int(x.get('shownChars',0) or 0) for x in observations),
          'duplicate_evidence':len(evidence_ids)-len(set(evidence_ids)),
          'tool_calls':len(tool_calls), 'unique_exact_commands':len(exact),
          'exact_command_repeats':sum(max(0,n-1) for n in exact.values()),
          'max_exact_command_count':max(exact.values()) if exact else 0,
          'repeat_denied':sum(x.get('event')=='repeat_denied' for x in tools),
          'compactions':compactions,
          'limits':{k:limits.get(k) for k in ('maxRequests','maxTools','maxTokens','maxCostMicroCny','timeoutMs')},
        })
print(json.dumps({'host':sys.argv[2],'roots':[str(x) for x in roots],'records':records,'errors':errors},ensure_ascii=False))
'''


SOURCES = [
    (
        "old236",
        [
            "/mnt/sdb/home/lizh639/thld-longcli3-20261125",
            "/mnt/sdb/home/lizh639/thld-tb2-failed3-20261125",
            "/mnt/sdb/home/lizh639/thld-tb2-retry2-20261125",
            "/mnt/sdb/home/lizh639/thld-tb2-regression6-20261126",
            "/mnt/sdb/home/lizh639/thld-tb2-regression6b-20261126",
            "/mnt/sdb/home/lizh639/thld-tb2-full89-20261126",
            "/mnt/sdb/home/lizh639/thld-tb2-full89-matched-20261126",
        ],
        [
            "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "IPQoS=none",
            "-i", "C:/Users/54177/.ssh/cubestudio_notebook", "lizh639@172.16.108.236",
        ],
    ),
    (
        "surf3",
        [
            "/mnt/data3/surf3/thld-tb2-full89-20261127",
            "/mnt/data3/surf3/thld-repair5-20261130",
        ],
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "IPQoS=none", "surf3-new"],
    ),
]


def remote_scan(host: str, roots: list[str], ssh: list[str]) -> dict:
    encoded = base64.b64encode(REMOTE_SCANNER.encode()).decode()
    command = "python3 -c \"import base64;exec(base64.b64decode('%s'))\" '%s' '%s'" % (
        encoded,
        json.dumps(roots, separators=(",", ":")),
        host,
    )
    run = subprocess.run(ssh + [command], text=True, capture_output=True, timeout=600)
    if run.returncode:
        raise RuntimeError(f"{host} scan failed ({run.returncode}): {run.stderr[-2000:]}")
    return json.loads(run.stdout)


def quantile(values: list[int], fraction: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[round((len(ordered) - 1) * fraction)]


def summarize(records: list[dict], scans: list[dict]) -> dict:
    # Exact migrated copies have the same session id and identical session bytes.
    groups: dict[tuple, list[dict]] = collections.defaultdict(list)
    for row in records:
        key = (
            row["session_id"] or row["requests_sha256"] or row["trial"],
            row["session_sha256"] or row["requests_sha256"],
        )
        groups[key].append(row)
    unique=[]; duplicates=[]
    for rows in groups.values():
        rows.sort(key=lambda x:(x["host"] != "old236",x["root"],x["trial"]))
        unique.append(rows[0])
        duplicates.extend(rows[1:])
    unique.sort(key=lambda x:(x["host"],x["root"],x["trial"]))
    active=[x for x in unique if x["request_count"] > 0]
    zero=[x for x in unique if x["request_count"] == 0]
    scored=[x for x in active if x["reward"] in (0,1)]
    passed=[x for x in scored if x["reward"]==1]
    failed=[x for x in scored if x["reward"]==0]
    tokens=[x["tokens"] for x in active]
    parts={k:sum(x["usage"][k] for x in active) for k in ('inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens')}
    total=sum(tokens)
    by_root=collections.Counter(x["root"] for x in unique)
    by_policy=collections.Counter(x["policy_id"] or 'missing' for x in active)
    by_status=collections.Counter(x["result_status"] or 'missing' for x in active)
    protocol_messages=collections.Counter()
    for x in active: protocol_messages.update(x["protocol_errors"])
    def brief(x):
        return {k:x[k] for k in ('task','host','root','trial','reward','tokens','request_count','tool_calls','repeat_denied','max_exact_command_count','compactions','result_status','result_error')}
    def group_stats(rows):
        live=[x for x in rows if x['request_count']>0]
        judged=[x for x in live if x['reward'] in (0,1)]
        wins=[x for x in judged if x['reward']==1]
        values=[x['tokens'] for x in live]
        token_parts={k:sum(x['usage'][k] for x in live) for k in ('inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens')}
        raw=sum(x['raw_chars'] for x in live); shown=sum(x['shown_chars'] for x in live)
        return {
          'trajectories':len(live),'scored':len(judged),'passed':len(wins),
          'pass_rate':len(wins)/len(judged) if judged else None,
          'tokens_total':sum(values),'tokens_mean':round(statistics.mean(values)) if values else None,
          'tokens_median':round(statistics.median(values)) if values else None,
          'cache_share':token_parts['cacheReadTokens']/sum(token_parts.values()) if sum(token_parts.values()) else None,
          'requests':sum(x['request_count'] for x in live),
          'route_selected':sum(x['events'].get('route_selected',0) for x in live),
          'route_switched':sum(x['events'].get('route_switched',0) for x in live),
          'with_switch':sum(x['events'].get('route_switched',0)>0 for x in live),
          'protocol_errors':sum(x['events'].get('protocol_error',0) for x in live),
          'review_deferred':sum(x['events'].get('review_deferred',0) for x in live),
          'exact_command_repeats':sum(x['exact_command_repeats'] for x in live),
          'repeat_denied':sum(x['repeat_denied'] for x in live),
          'duplicate_evidence':sum(x['duplicate_evidence'] for x in live),
          'compactions':sum(x['compactions'] for x in live),
          'raw_chars':raw,'shown_chars':shown,'filter_ratio':shown/raw if raw else None,
        }
    policy_groups=collections.defaultdict(list)
    root_groups=collections.defaultdict(list)
    for x in unique:
        policy_groups[x['policy_id'] or 'missing'].append(x)
        root_groups[x['root']].append(x)
    error_counts=collections.Counter(x['result_error'] or 'none' for x in active)
    status_reward=collections.Counter('%s|%s' % (x['result_status'] or 'missing',x['reward']) for x in active)
    switched=[x for x in active if x['events'].get('route_switched',0)>0]
    unswitched=[x for x in active if not x['events'].get('route_switched',0)]
    protocol_bad=[x for x in active if x['events'].get('protocol_error',0)>0]
    protocol_clean=[x for x in active if not x['events'].get('protocol_error',0)]
    task_groups=collections.defaultdict(list)
    for x in active: task_groups[x['task']].append(x)
    scored_task_groups={k:v for k,v in task_groups.items() if any(x['reward'] in (0,1) for x in v)}
    ever_passed=sorted(k for k,v in scored_task_groups.items() if any(x['reward']==1 for x in v))
    never_passed=sorted(k for k,v in scored_task_groups.items() if not any(x['reward']==1 for x in v))
    canonical=json.dumps(unique,sort_keys=True,separators=(',',':')).encode()
    return {
      'coverage':{
        'roots_requested':sum(len(x['roots']) for x in scans), 'artifacts':len(records),
        'unique_trajectories':len(unique), 'active_trajectories':len(active),
        'zero_request_artifacts':len(zero), 'deduplicated_copies':len(duplicates),
        'parse_errors':[e for scan in scans for e in scan['errors']],
        'catalog_sha256':hashlib.sha256(canonical).hexdigest(), 'by_root':dict(by_root),
      },
      'outcomes':{
        'scored':len(scored),'passed':len(passed),'failed':len(failed),'unscored_active':len(active)-len(scored),
        'pass_rate_scored':len(passed)/len(scored) if scored else None,'result_status':dict(by_status),
        'result_errors':dict(error_counts),'status_reward':dict(status_reward),
        'status_reward_mismatches':[brief(x) for x in active if (x['result_status']=='engineering_failure' and x['reward']==1) or (x['result_status']=='completed' and x['reward']==0)],
      },
      'by_policy':{key:group_stats(rows) for key,rows in policy_groups.items()},
      'by_root':{key:group_stats(rows) for key,rows in root_groups.items()},
      'contrasts':{
        'switched':group_stats(switched),'no_switch':group_stats(unswitched),
        'protocol_error':group_stats(protocol_bad),'protocol_clean':group_stats(protocol_clean),
      },
      'task_level':{
        'unique_tasks':len(task_groups),'scored_unique_tasks':len(scored_task_groups),
        'ever_passed':len(ever_passed),'never_passed':len(never_passed),
        'never_passed_tasks':never_passed,
        'attempt_counts':dict(sorted(((k,len(v)) for k,v in task_groups.items()),key=lambda x:(-x[1],x[0]))),
        'switched_trajectories':[brief(x) | {'switches':x['events'].get('route_switched',0)} for x in switched],
      },
      'tokens':{
        'total':total,'mean':round(statistics.mean(tokens)) if tokens else None,
        'median':round(statistics.median(tokens)) if tokens else None,
        'p25':quantile(tokens,.25),'p75':quantile(tokens,.75),'max':max(tokens) if tokens else None,
        'parts':parts,'cache_share':parts['cacheReadTokens']/sum(parts.values()) if sum(parts.values()) else None,
        'pass_total':sum(x['tokens'] for x in passed),'pass_mean':round(statistics.mean(x['tokens'] for x in passed)) if passed else None,
        'fail_total':sum(x['tokens'] for x in failed),'fail_mean':round(statistics.mean(x['tokens'] for x in failed)) if failed else None,
      },
      'control':{
        'policy_ids':dict(by_policy),
        'route_selected':sum(x['events'].get('route_selected',0) for x in active),
        'route_switched':sum(x['events'].get('route_switched',0) for x in active),
        'trajectories_with_switch':sum(x['events'].get('route_switched',0)>0 for x in active),
        'protocol_errors':sum(x['events'].get('protocol_error',0) for x in active),
        'trajectories_with_protocol_error':sum(x['events'].get('protocol_error',0)>0 for x in active),
        'review_deferred':sum(x['events'].get('review_deferred',0) for x in active),
        'protocol_messages':dict(protocol_messages),
      },
      'execution':{
        'requests':sum(x['request_count'] for x in active),'tools':sum(x['tool_calls'] for x in active),
        'exact_command_repeats':sum(x['exact_command_repeats'] for x in active),
        'repeat_denied':sum(x['repeat_denied'] for x in active),
        'duplicate_evidence':sum(x['duplicate_evidence'] for x in active),
        'compactions':sum(x['compactions'] for x in active),
        'raw_chars':sum(x['raw_chars'] for x in active),'shown_chars':sum(x['shown_chars'] for x in active),
        'filter_ratio':sum(x['shown_chars'] for x in active)/sum(x['raw_chars'] for x in active) if sum(x['raw_chars'] for x in active) else None,
      },
      'top_tokens':[brief(x) for x in sorted(active,key=lambda x:x['tokens'],reverse=True)[:15]],
      'top_exact_repetition':[brief(x) for x in sorted(active,key=lambda x:(x['max_exact_command_count'],x['exact_command_repeats']),reverse=True)[:15]],
      'top_protocol_errors':[brief(x) | {'protocol_errors':x['protocol_errors'],'review_deferred':x['events'].get('review_deferred',0)} for x in sorted(active,key=lambda x:(x['events'].get('protocol_error',0),x['events'].get('review_deferred',0)),reverse=True)[:15]],
      'limits':dict(collections.Counter(json.dumps(x['limits'],sort_keys=True) for x in active)),
      'zero_request_examples':[brief(x) for x in zero[:20]],
    }


def main() -> None:
    scans=[remote_scan(*source) for source in SOURCES]
    records=[row for scan in scans for row in scan['records']]
    print(json.dumps(summarize(records,scans),ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
