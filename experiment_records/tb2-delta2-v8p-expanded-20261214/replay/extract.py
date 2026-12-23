"""Read-only extraction on surf3. stdout contains selected observation fields, never model messages."""
from pathlib import Path
import json, re, hashlib
base = Path('/mnt/data3/surf3/tb2-delta2-harness-v8-dev1-20261214')
load = lambda path: json.loads(path.read_bytes())
traces = {}
for r in load(base/'admissions.json')['rows']:
    if r['task'] != 'train-fasttext':
        continue
    arm = r['arm']
    (live,) = (base/'jobs'/r['job']).glob('*/agent/live')
    (journal,) = (live/'kz').glob('*.jsonl')
    rows, started, usage = [], False, {}
    for line, raw in enumerate(journal.read_bytes().splitlines(), 1):
        e = json.loads(raw)
        if isinstance(e.get('usage'),dict) and 'requests' in e['usage']:
            usage = {k:e['usage'][k] for k in ('requests','tools','nativeActions') if k in e['usage']}
        row = {k:e[k] for k in ('time','hostSeq','event','reason','status') if k in e}
        row['line'] = line
        if e['event'] in ('outcome','background_job_evidence'):
            ev = e['evidence']
            if int(ev['id'][1:]) < 20:
                continue
            started = True
            keep = ('id','tool','turn','callId','executed','complete','exitCode','clean','failureObserved',
                    'executionStatus','nativeToolError','checkStatus','taskSuccess','displayPartial','category',
                    'command','stdout','stderr','jobStage','jobId','aborted','timedOut','before','after')
            evidence = {k:ev[k] for k in keep if k in ev}
            if not evidence.get('command') or not isinstance(evidence.get('command'),str):
                raise RuntimeError('Unexpected command metadata')
            for k in ('command','stdout','stderr'):
                content = evidence.get(k) or ''
                if re.search(r'(?i)(authorization:|bearer\s|sk-[a-z0-9]{8,}|access[_-]?key|secret|password|\btoken\s*[:=]|/home/|/mnt/)',content):
                    raise RuntimeError('Unexpected sensitive content')
                if len(content)>1800:
                    evidence[k] = content[:550] + '\n[...]\n' + content[-900:]
                    row.setdefault('shortened',[]).append(k)
            row['evidence'] = evidence
        elif e['event'] not in ('completion_review_admission','completion_review_deferred',
                                 'completion_advisory','completion_advisory_unchanged'):
            continue
        else:
            row['usage'] = usage
        if started:
            rows.append(row)
    assert r['engineering_clean'] is True and r['state']=='done'
    traces[arm] = dict(source=base.name, job=r['job'], sha256=hashlib.sha256(journal.read_bytes()).hexdigest(),
        official=load(live.parents[1]/'result.json')['verifier_result']['rewards']['reward'], events=rows)
assert set(traces)=={'incumbent','challenger'}
print(json.dumps(traces,indent=2))
