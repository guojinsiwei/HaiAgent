"""Offline paired comparison. Run on the local status snapshot or a fresh report."""
import hashlib
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
old = root.parent / 'dr-five25-20261219'
report = json.loads((Path(sys.argv[1]) if len(sys.argv) > 1 else root / 'start-status.json').read_bytes())
source = hashlib.sha256((root / 'source.json').read_bytes()).hexdigest()
arms = {'delta': {}, 'recuris': {}, 'delta_v4': {}}
def insert(arm, task, score, tokens):
    assert arm in arms and task not in arms[arm]
    assert score in (0, 1) and int(tokens) > 0
    arms[arm][task] = (int(score), int(tokens))
for x in json.loads((old / 'snapshot.json').read_bytes())['rows']:
    assert x['state']=='scored' and x['requests']==x['identified']==x['settled']
    arm, score = x['arm'], x['score']
    if x['id'] == 'tb21:path-tracing':
        proof = json.loads((root / (arm + '-path-verified.json')).read_bytes())
        assert proof['job'] == x['job'] and proof['tests']['tests'] == 5
        assert proof['test'] == '572e68b2843191d29592faf42a405861b7958d8e894868b74c5a8886b53eb879'
        assert proof['score'] == int(proof['tests']['passed'] == 5)
        score = proof['score']
    insert(arm, x['id'], score, x['tokens'])
tasks = set(arms['delta'])
assert len(tasks) == 25 and tasks == set(arms['recuris'])
assert len(report['rows']) == 25 and {x['id'] for x in report['rows']} == tasks
for row in report['rows']:
    if row['state'] == 'scored':
        assert row['arm'] == 'delta_v4' and row['source'] == source
        assert row['requests'] == row['identified'] == row['settled']
        insert('delta_v4', row['id'], row['score'], row['tokens'])

def summary(names, ids):
    passed = [task for task in ids if all(arms[a][task][0] == 1 for a in names)]
    return dict(n=len(ids), common_pass=len(passed), arms={
        a: dict(passed=sum(arms[a][t][0] for t in ids),
                tokens=sum(arms[a][t][1] for t in ids),
                common_pass_tokens=sum(arms[a][t][1] for t in passed)) for a in names})
paired = arms['delta_v4'].keys()
print(json.dumps(dict(time=report['time'], corrected_controls=summary(['delta','recuris'], tasks),
                      matched=summary(list(arms), paired) if paired else None), indent=2))
