"""Revalidate the unchanged, genuinely learned proposal under a new source lock.

Run in the isolated server study directory. No model client is created.
"""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess

root = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--revision', default='r4')
revision = parser.parse_args().revision
assert revision.isalnum()
node = Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/node')
runtime = root/f'runtime-{revision}'
registry = root/f'registry-{revision}'
assert not registry.exists(), 'preserve existing registry'
proposal_path = root/'learning-r2/collaboration-learning/proposal.json'
proposal = json.loads(proposal_path.read_bytes())
source = root/'registry-r3/sources'/f"{proposal['source_sha256']}.json"
assert hashlib.sha256(source.read_bytes()).hexdigest() == proposal['source_sha256']
for kind in ('request', 'response'):
    path = Path(proposal['analysis'][kind+'_path'])
    assert path.resolve().is_relative_to(root.resolve())
    assert hashlib.sha256(path.read_bytes()).hexdigest() == proposal['analysis'][kind+'_sha256']

def run(*args):
    return json.loads(subprocess.check_output([str(node), str(runtime/'cli.mjs'), *args], text=True))

lock = run('lock')
assert lock['sha256'] == json.loads((root/f'source-lock-{revision}.json').read_bytes())['sha256']
run('init', '--registry', str(registry))
run('ingest', '--registry', str(registry), '--snapshot', str(source), '--provenance', 'production_snapshot')
result = run('propose', '--registry', str(registry), '--proposal', str(proposal_path))
old = json.loads((root/'registry-r3/experience-store.json').read_bytes())
new = run('status', '--registry', str(registry))
old_candidate, = [v for v in old['versions'].values() if v['parent']]
new_candidate, = [v for v in new['versions'].values() if v['parent']]
assert new_candidate['experiences'] == old_candidate['experiences']
assert not new_candidate['quarantined']
record = {'runtime_sha256':lock['sha256'], 'previous_runtime_sha256':old['runtime_sha256'],
          'candidate_id':new_candidate['id'], 'old_candidate_id':old_candidate['id'],
          'experience_contents_unchanged':True, 'experience_count':len(new_candidate['experiences']),
          'proposal_sha256':hashlib.sha256(proposal_path.read_bytes()).hexdigest(), 'model_calls':0}
(root/f'candidate-migration-{revision}.json').write_text(json.dumps(record, indent=2)+'\n')
print(json.dumps(record))
