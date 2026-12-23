"""Read the historical pilot journals on surf3 using python3 -B - and emit JSON."""
import hashlib
import json
from pathlib import Path
import re

BASE = Path('/mnt/data3/surf3')
ROUTE = ('semantic_route_selected', 'semantic_route_switched')
FIELDS = {
    **{tag: ('from', 'to', 'revision', 'source') for tag in ROUTE},
    'semantic_route_action': ('tool', 'callId', 'route_id'),
    'semantic_route_observation': ('route_id', 'callId', 'evidence_id', 'revision'),
}
PUBLIC = ('id', 'callId', 'tool', 'executed', 'complete', 'jobStage',
          'nativeToolError', 'checkStatus', 'exitCode', 'failureObserved')


def compact(row):
    result = {k: row[k] for k in PUBLIC if k in row}
    for k in ('key', 'stdout', 'stderr', 'before', 'after'):
        if k not in row:
            continue
        value = row[k]
        if value is None or (k in ('before', 'after') and
                             re.fullmatch('sha256:[0-9a-fA-F]{64}', value)):
            result[k] = value
        else:
            raw = json.dumps(value, sort_keys=True).encode()
            result[k] = hashlib.sha256(raw).hexdigest()
    return result


def events(journal):
    rows = {}
    with journal.open('rb') as stream:
        for line in stream:
            e = json.loads(line)
            tag = e['event']
            if tag == 'outcome' and e.get('evidence'):
                row = e['evidence']
                rows[row['id']] = compact(row)
            if tag not in FIELDS:
                continue
            item = {'event': tag, **{k: e[k] for k in FIELDS[tag] if k in e}}
            if tag in ROUTE and 'trigger' in e:
                trigger = e['trigger']
                item['trigger'] = None if trigger is None else {
                    k: trigger[k] for k in ('kind',) if k in trigger}
            if tag == 'semantic_route_observation':
                row = rows[e['evidence_id']]
                if row['callId'] != e['callId']:
                    raise ValueError('observation not bound to the original call')
                item['row'] = row
            yield item


def trials():
    for run in sorted(BASE.glob('delta2-evo-pilot-20261214*/study/results/*/run.json')):
        if json.loads(run.read_bytes())['engineeringClean'] is not True:
            continue
        official = json.loads((run.parent / 'official.json').read_bytes())
        if official['score'] not in (0, 1) or not official['id'].startswith(('swegym:', 'appworld:')):
            raise ValueError('invalid pilot result')
        journal, = (run.parent / 'kz').glob('*.jsonl')
        yield dict(task=official['id'], score=official['score'], events=list(events(journal)))


if __name__ == '__main__':
    print(json.dumps(list(trials()), separators=(',', ':')))
