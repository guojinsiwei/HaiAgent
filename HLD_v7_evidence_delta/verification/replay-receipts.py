"""Read the mother's 25 archived journals on the source host, output ID mappings only."""
import hashlib
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
assert root.name == 'tb2-hld-v7-repair-recorded30-6c3b426a130b-9e0ccdc88cf6'
output = {}
for live in sorted(root.glob('jobs/tb2-iteration-hld-new-*/*/agent/live')):
    task = live.parents[2].name.removeprefix('tb2-iteration-hld-new-')
    journal, = (live / 'kz').glob('*.jsonl')
    archive = journal.with_name(journal.stem + '-evidence')
    data = journal.read_bytes()
    rows = []
    for line in data.splitlines():
        event = json.loads(line)
        if event.get('event') != 'outcome':
            continue
        row = event.get('evidence') or {}
        call = row.get('callId')
        if (call and not row.get('jobStage') and row.get('rawRef') == 'native DSH call ' + call
                and (archive / (row['id'] + '.json')).is_file()):
            rows.append([row['id'], call, row['turn'], row['tool'], event['time']])
    output[task] = {'journal': str(journal.relative_to(root)),
                    'journal_sha256': hashlib.sha256(data).hexdigest(), 'rows': rows,
                    'archive_ids': sorted(p.stem for p in archive.glob('E*.json') if p.is_file())}
assert len(output) == 25
print(json.dumps(output, separators=(',', ':')))
