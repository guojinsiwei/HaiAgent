"""Offline DeepSeek tokenizer comparison on the 25 original mother sessions.

Usage: python count-replay.py <tokenizer.json> <dir containing jobs/, evidence-index.json> <result.json>
Get evidence-index.json using replay-receipts.py on the archived run root.
Requires tokenizers 0.22.2, Node >=24.4 and the workspace DSH packages.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from tokenizers import Tokenizer

VERIFY = Path(__file__).resolve().parent
WORKSPACE = VERIFY.parent.parent
TOKENIZER_DIGEST = '8f9f37ca37fdc4f5fd36d5cf4d3b0e8392edb4e894fd10cc0d70b4957c8633cf'
MOTHER = '6c3b426a130b829c14ad2a983536b436043f6f79a1916266bf0c7035c5699ff0'
ARMS = ('mother', 'panel_only', 'candidate')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def main():
    tokenizer_path, sessions, output = map(Path, sys.argv[1:])
    assert digest(tokenizer_path) == TOKENIZER_DIGEST
    os.environ.setdefault('RAYON_NUM_THREADS', '4')
    tokenizer = Tokenizer.from_file(str(tokenizer_path))
    index = WORKSPACE / 'HLD_v7_trace25/verification/paired-traces.json'
    parent_lock = WORKSPACE / 'HLD_v7_paired_repair/verification/source-lock.json'
    assert json.loads(parent_lock.read_bytes())['candidate'] == MOTHER
    source = json.loads(index.read_bytes())
    pairs = source['pairs']
    expected_roster = [p for p in (sessions/'jobs').iterdir() if p.is_dir()]
    assert len(expected_roster) == len(pairs) == 25
    os.environ.setdefault('TOKENIZERS_PARALLELISM', 'true')

    candidate_lock = VERIFY/'source-lock.json'
    locked = json.loads(candidate_lock.read_bytes())
    module_hashes = {p.name:digest(p) for p in sorted((VERIFY.parent/'src').glob('*.mjs'))}
    assert locked['files'] == module_hashes and locked['parent'] == MOTHER
    assert sha256(json.dumps(module_hashes, separators=(',',':')).encode()).hexdigest() == locked['candidate']

    def count_trial(task, baseline):
        trial = Path(baseline['trial']).name
        task_dir = sessions/'jobs'/('tb2-iteration-hld-new-'+task)/trial
        session, = task_dir.glob('agent/live/dsh-home/sessions/*/*/session.v4.jsonl.zstd')
        with tempfile.TemporaryDirectory(prefix='evidence-delta-count-') as scratch:
            freq_path = Path(scratch)/'blocks.json'
            completed = subprocess.run([
                'node','--no-warnings','--loader',(WORKSPACE/'HLD_cli/scripts/offline-dependency-loader.mjs').as_uri(),
                str(VERIFY/'replay-session.mjs'),str(session),str(freq_path),
                str(sessions/'evidence-index.json'),task,
            ], capture_output=True, text=True, encoding='utf-8')
            if completed.returncode:
                raise RuntimeError(f'{task}: {completed.stderr[-1800:]}')
            row = json.loads(completed.stdout)
            assert row['journal_sha256'] in baseline['journal_hashes'].values()
            assert row['solver_responses'] == row['verified_decisions']
            archived_solver_requests = baseline['request_roles']['solver']
            assert 0 <= archived_solver_requests - row['solver_responses'] <= baseline['unknown_requests']
            freq = json.loads(freq_path.read_bytes())
            totals = [0,0,0]
            for start in range(0,len(freq),48):
                batch = freq[start:start+48]
                lengths = tokenizer.encode_batch_fast([text for text,_ in batch],add_special_tokens=False)
                for (_,counts),encoding in zip(batch,lengths,strict=True):
                    for i,multiplier in enumerate(counts):
                        totals[i] += len(encoding)*multiplier
        print(f"{task} {row['solver_responses']} {totals}",flush=True)
        return {'task':task,'archived_reward':baseline['reward'],'archived_engineering_clean':baseline['engineering_clean'],
                'session':session.relative_to(sessions).as_posix(),'archived_all_roles_known':baseline['known_tokens'],
                'archived_solver_requests':archived_solver_requests,'archived_missing_usage':baseline['unknown_requests'],
                **row,**dict(zip(ARMS,totals))}

    rows = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(count_trial,task,v['new']) for task,v in sorted(pairs.items())]
        for job in as_completed(futures):
            rows.append(job.result())
    rows.sort(key=lambda row:row['task'])

    def aggregate(records):
        keys = (*ARMS,'solver_responses','archived_solver_input','usage_missing','historical_history_calls',
                'compactions','snapshots','updates','verified_decisions','retired_native_results','retired_receipt_blocks',
                'archived_all_roles_known','archived_solver_requests','archived_missing_usage',
                'same_step_summaries','retired_history_pages','empty_evidence_decisions','delivered_rows',
                'retrievable_receipts')
        sums = {key:sum(row[key] for row in records) for key in keys}
        return {'tasks':len(records),**sums,'saved':sums['mother']-sums['candidate'],
                'max_retirement_id_distance':max(r['max_retirement_id_distance'] for r in records),
                'saved_pct':100*(1-sums['candidate']/sums['mother']),
                'baseline_error_pct':100*(sums['mother']/sums['archived_solver_input']-1)}

    assert {p.name:digest(p) for p in sorted((VERIFY.parent/'src').glob('*.mjs'))} == module_hashes
    assert locked == json.loads(candidate_lock.read_bytes())
    result = {'mother':MOTHER,'campaign':source['campaign'],'tokenizer':'DeepSeek-V4-Flash',
              'tokenizer_sha256':TOKENIZER_DIGEST,'tokenizers_version':version('tokenizers'),
              'measurement':'Per archived Solver assistant response, local tokenization of visible DSH messages and serialized tool definitions. Roles, headers, tools, actions, summaries, historical retrieval calls and compaction boundaries fixed. No model calls or shell actions replayed. Provider framing, generated output, additional retrievals and auxiliary-role requests excluded. A fixed runtime pointer is charged on every historical KZ runtime-context event.',
              'report_condition':'All 25 independently scored historical official trials; groups use original official scores.',
              'archive_index_sha256':digest(index),'receipt_map_sha256':digest(sessions/'evidence-index.json'),
              'candidate':locked['candidate'],'candidate_modules':module_hashes,
              'all':aggregate(rows),'official_pass':aggregate([r for r in rows if r['archived_reward']==1]),
              'official_fail':aggregate([r for r in rows if r['archived_reward']==0]),'rows':rows}
    output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(result['all'])

if __name__ == '__main__':
    main()
