"""Read-only R11 snapshot. Run in the experiment root with python -B ops/observe11.py.

Requests are physical transport attempts, including requests still in the queue.
Headers confirm upstream contact. Returned counts complete responses. Settled
requires matching host and worker usage, even for discarded and retried replies.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
from urllib.parse import urlsplit


EVENTS = ('evo_started','evo_operation','evo_skipped','evo_committed','evo_window_end')
FIELDS = ('endpoint_host','peer','requested','returned','version','snapshot','fingerprint')
METRICS = ('jobs requests headers returned released settled tokens unsettled retries '
           'reconciliation_required missing_model undisclosed_version missing_fingerprint '
           'tools workflow_jobs switched followed scored passed errors pending invalid_grade').split()


def safe(p):
    # Only paths derived from the fixed experiment tree, never journal-provided paths.
    return p.is_file() and p.resolve()==p.absolute()


def read(p):
    return json.loads(p.read_bytes()) if safe(p) else {}


def events(p):
    if not safe(p):
        return
    with p.open('rb') as src:
        for line in src:
            if line.strip():
                try:
                    yield json.loads(line)
                except ValueError:
                    if line.endswith(b'\n'):
                        raise ValueError('invalid journal record') from None


def label(v):
    if (isinstance(v,str) and re.fullmatch(r'[a-zA-Z0-9._:+-]{1,100}',v)
            and not re.search(r'(?i)(sk-|rk-|bearer)',v)):
        return v
    return None


def meter(a,stats,versions):
    calls = defaultdict(dict)
    for name in ('host-ledger.jsonl','provider-events.jsonl'):
        for e in events(a/name):
            if e.get('lease'):
                calls[e['lease']][e['event']] = e
    for rows in calls.values():
        q = rows.get('request')
        if not q:
            continue
        stats['requests'] += 1
        stats['headers'] += int('headers' in rows or 'response_headers' in rows)
        stats['retries'] += int(bool(q.get('attempt')))
        stats['returned'] += int(rows.get('response',{}).get('complete') is True)
        stats['released'] += int('release' in rows)
        stats['reconciliation_required'] += int('reconciliation_required' in rows)
        accepted = rows.get('settlement_accepted',{})
        usage = rows.get('settled',{}).get('usage')
        if (usage and usage==accepted.get('usage') and
                all(type(n) is int and n>=0 for n in usage.values()) and
                sum(usage.values())==accepted.get('tokens')):
            stats['settled'] += 1
            stats['tokens'] += accepted['tokens']
        else:
            stats['unsettled'] += 1
        ident = rows.get('llm_identity',{})
        terminal = rows.get('terminal',{})
        def value(key):
            return label(ident.get(key) or terminal.get(key) or rows.get('headers',{}).get(key))
        model = label(ident.get('returned_model') or terminal.get('model'))
        version,snapshot,fp = (value(k) for k in ('model_version','model_snapshot','system_fingerprint'))
        if 'response' in rows or terminal:
            stats['missing_model'] += int(not model)
            stats['undisclosed_version'] += int(not (version or snapshot))
            stats['missing_fingerprint'] += int(not fp)
        host = label(urlsplit(q.get('endpoint') or '').hostname)
        versions[(host,label(q.get('peer')),label(q.get('requested_model')),model,version,snapshot,fp)] += 1


def workflow(a,stats):
    hit = False
    for journal in (a/'kz').glob('*.jsonl'):
        target = commit = None
        for e in events(journal):
            kind = e['event']
            if kind in EVENTS:
                stats[kind] += 1
            if kind=='evo_started':
                hit = True
                target = None
            elif kind=='evo_committed':
                target,commit = e.get('to'),e.get('commitSeq')
                stats['switched'] += int(bool(target) and target!=e.get('from'))
            elif kind=='evo_window_end' or (kind=='semantic_planner_started' and e.get('commitSeq')!=commit):
                target = None
            elif kind=='outcome':
                r = e.get('evidence') or {}
                if (r.get('executed') is not True or r.get('jobStage') not in (None,'final')
                        or str(r.get('callId')).startswith(('kz-critic-','kz-rollback-'))):
                    continue
                stats['tools'] += 1
                if target and target==r.get('semanticRoute'):
                    stats['followed'] += 1
                    target = None
    stats['workflow_jobs'] += int(hit)


def snapshot():
    groups = ('generation','native','r11')
    counts = {k:Counter(dict.fromkeys((*METRICS,*EVENTS),0)) for k in groups}
    versions = {k:Counter() for k in groups}
    for a in sorted(Path('generation').glob('proposal-*')):
        counts['generation']['jobs'] += 1
        counts['generation']['pending'] += int(not safe(a/'result.json'))
        meter(a,counts['generation'],versions['generation'])
    for f in sorted(Path('runs').glob('*/assignment.json')):
        c = read(f)
        group = c.get('label')
        if group not in ('native','r11'):
            raise ValueError('unexpected R11 assignment')
        d = f.parent
        a = d/'parent/audit'
        s = counts[group]
        s['jobs'] += 1
        meter(a,s,versions[group])
        workflow(a,s)
        z = read(d/'outcome.json')
        if not z:
            s['pending'] += 1
        elif z.get('status')=='error':
            s['errors'] += 1
        else:
            grade = read(a/'official.json')
            if (z.get('status')=='scored' and z.get('job')==c['job']==d.name
                    and z.get('experiment')==c['experiment'] and z.get('label')==group
                    and z.get('task')==c['row']['id']==grade.get('id')
                    and grade.get('score')==z.get('score') in (0,1)):
                s['scored'] += 1
                s['passed'] += int(z['score'])
            else:
                s['invalid_grade'] += 1
    p = read(Path('progress.json'))
    out = dict(active=len(p.get('active',[])), waiting=len(p.get('waiting',[])),
               blocked=any(safe(Path(k)) for k in ('HOLD','STOP','USER-STOP')))
    if safe(Path('worker-slots11.json')):
        slots=read(Path('worker-slots11.json'))
        out.update(active=len(slots['live']),waiting=out['waiting']+len(slots['waiting']),
                   admission_waiting=len(slots['waiting']))
    for k in groups:
        out[k] = dict(counts[k],versions=[dict(zip(FIELDS,v),requests=n)
                    for v,n in versions[k].items()])
    return out


if __name__=='__main__':
    if Path.cwd().name not in ('delta-evo-r11-20261217','delta-evo-r11-20261217-repair1'):
        raise SystemExit('R11 deployment root required')
    out=snapshot()
    if Path.cwd().name.endswith('-repair1'):
        out['merged']=read(Path('merged11.json')).get('summary')
        out['retained']=len(read(Path('recovery11.json')).get('retained',{}))
    print(json.dumps(out,sort_keys=True))
