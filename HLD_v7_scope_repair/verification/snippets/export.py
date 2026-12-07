"""Read only the pinned public tasks and pre-decision observations from the historical host."""
import hashlib
import json
from pathlib import Path

home = Path('/mnt/sdb/home/lizh639')
recent = 'tb2-hld-v7-paired-round-eight-2e239b61afd3-9741744785ec'
mother = 'tb2-hld-v7-repair-recorded30-6c3b426a130b-9e0ccdc88cf6'
trials = [
    (mother, 'cobol-modernization', 'MohimXK', '8f46c83dda287236ddd962dcd28b75b4bbde71af3b852a9266b8237ddac556e5',
     'b4dbfdd0c1bcda28acfbdb850b20df05f4da050a26e99004acdb6b500e790943', [49, 50, 51, 52]),
    (recent, 'bn-fit-modify', 'Ro8SHNx', '585597fcdf6b0dc71cded0417d74e158f6d2a15a1aaa9afa67cd9dc681b882b3',
     '761e7968d90b95568b7071d402da16ede293be2bd419e2290d9cd7a9dfe3e1af', [60]),
    (recent, 'raman-fitting', 'wjZirMp', '60b36f1e4dbfebc4f11b30d30649bb458697d926081ffc202d7c252c06479705',
     '15a7cec94a37018617ac7c5e03c10d1ee8b44731084143290db1cadae66d56b8', []),
]

def pinned_file(directory, suffix, digest):
    file, = directory.glob(suffix)
    contents = file.read_bytes()
    if hashlib.sha256(contents).hexdigest() != digest:
        raise ValueError('source changed: ' + file.name)
    return contents

snippets = {}
for campaign, task, run, journal, checkpoint, ids in trials:
    directory = home / campaign / 'jobs' / ('tb2-iteration-hld-new-' + task) / (task + '__' + run) / 'agent/live/kz'
    data = json.loads(pinned_file(directory, '*.json', checkpoint))
    rows = [json.loads(line) for line in pinned_file(directory, '*.jsonl', journal).splitlines()]
    reviews = [row for row in rows if row['event'] == 'monitor_review']
    if task == 'raman-fitting':
        # The true next Monitor turn after the repeated fits. Exclude its answer.
        event, = [item for item in reviews if item['recovery_clock'] == 52]
        wanted = set(event['supplied_ids'])
        previous = [item for item in reviews if item['hostSeq'] < event['hostSeq']][-1]['review']
        session = {'previous_review': {k: previous[k] for k in ('reason','evidence_ids','next_check','verdict')}}
        rows = [row for row in rows if row['hostSeq'] < event['hostSeq']]
    else:
        wanted = {'E' + str(i) for i in ids}
        session = {}
    for row in rows:
        if row['event'] != 'outcome':
            continue
        e = row.get('evidence') or {}
        if e.get('id') not in wanted:
            continue
        text = {k: e.get(k) for k in ('id','tool','complete','executed','exitCode','checkStatus','semanticRoute')}
        for k, bound in [('command',850),('stdout',1100),('stderr',400)]:
            text[k] = (e.get(k) or '')[:bound]
        session.setdefault('observations',{})[e['id']] = text
    assert set(session['observations']) == wanted
    session.update(task=data['full']['taskGoal'], journal=journal, checkpoint=checkpoint)
    snippets[task] = session
print(json.dumps(snippets, ensure_ascii=True))
