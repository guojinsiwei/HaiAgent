"""Export read-only receipt features for local replay. No archived commands run."""
from pathlib import Path
import gzip
import hashlib
import json


def export(trials, destination):
    archive = {}
    for group, task, trial, expected in trials:
        journal, = (Path(trial) / 'agent/live/kz').glob('*.jsonl')
        digest = hashlib.sha256()
        rows = []
        examples = {}
        with journal.open('rb') as stream:
            for line in stream:
                digest.update(line)
                event = json.loads(line)
                if event['event'] not in ('outcome', 'background_job_evidence'):
                    continue
                row = event.get('evidence') or {}
                # Preserve breaks (including null outcomes) and the raw equality
                # conditions. Original stdout/stderr and commands are unnecessary.
                reduced = {k: row[k] for k in ('id','tool','executed','complete','exitCode','nativeToolError','jobStage',
                           'before','after','rawHashes','key','semanticRoute','checkStatus') if k in row}
                reduced['stdout'] = 'x' if row.get('stdout','').strip() else ''
                reduced['stderr'] = 'x' if row.get('stderr','').strip() else ''
                cid = row.get('callId',event.get('callId',''))
                reduced['callId'] = cid if cid.startswith(('kz-critic-','kz-rollback-')) else row.get('id','unrecorded')
                rows.append(reduced)
                if group == 'current' and (task,row.get('id')) in (
                        ('path-tracing','E100'),('path-tracing','E101'),
                        ('write-compressor','E206'),('write-compressor','E207')):
                    examples[row['id']] = row.get('arguments',{}).get('command', row.get('command',''))
        if digest.hexdigest() != expected:
            raise ValueError(f'journal digest mismatch for {group}/{task}')
        archive[group+'/'+task] = dict(sha256=expected,rows=rows,example_commands=examples)
    raw = json.dumps(archive,separators=(',',':'),ensure_ascii=True).encode('ascii')
    destination.write(gzip.compress(raw,compresslevel=9,mtime=0))


if __name__ == '__main__':
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('census', type=Path, help='mechanism-census.json from the trajectory audit')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    index = json.loads(args.census.read_text(encoding='utf-8'))
    rows = [(group, task, case['trial'], case['hashes']['kz'])
            for group, cases in index['groups'].items() for task, case in cases.items()]
    with args.output.open('xb') as file:
        export(rows, file)

