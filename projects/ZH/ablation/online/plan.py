"""Paired prequential MiniWoB streams. Preparing this file incurs no API cost."""
import hashlib,json
from pathlib import Path

ARMS=('full','without_local','without_task','without_collaboration')
TEMPLATES={'form-sequence':'form','form-sequence-2':'form','form-sequence-3':'form',
    'book-flight-nodelay':'form','search-engine':'search','phone-book':'search',
    'email-inbox-forward':'navigation','email-inbox-reply':'navigation',
    'email-inbox-star-reply':'navigation','navigate-tree':'navigation'}


def tasks(seed,split,names=None):
    return [{'id':f'miniwob-{name}-{seed}','name':name,'seed':seed,'domain':TEMPLATES[name],
             'split':split} for name in (names or TEMPLATES)]


def build_manifest():
    stream=[row for seed in range(41000,41010) for row in tasks(seed,'train')]
    checkpoints=[]
    # The final ten scores complete the evaluation; there is no unmeasured last update.
    for batch in range(1,10):
        checkpoints.append({'after_episode':batch*10,
            'local_sources':tasks(51000+batch,'development',['form-sequence-3','search-engine','email-inbox-forward']),
            'task_validation':tasks(61000+batch,'development',['form-sequence-3','search-engine','navigate-tree'])})
    return {'schema_version':1,'mode':'online_prequential','arms':list(ARMS),'workers':4,
        'per_arm':100,'batch_size':10,'tasks':stream,'checkpoints':checkpoints,
        'evolution_plan':{'min_distinct_training_tasks':10,'min_domains':3},
        'benchmark_commit':'7fd85d71a4b60325c6585396ec4f48377d049838',
        'learning_order':'score current task -> seal trajectory -> learn at batch boundary -> validate -> publish -> later tasks',
        'initialization':'empty independent registries; identical initial main workflow',
        'metric_note':'Online cumulative success and ten-task learning curves; shared task families, distinct seeds. Development runs are excluded from the 100 scored episodes.'}


def encoded(value):
    return (json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode('utf-8')


def sha(value):return hashlib.sha256(encoded(value)).hexdigest()


def validate_manifest(manifest):
    if manifest!=build_manifest():raise ValueError('online manifest differs from the predeclared paired stream')
    all_tasks=manifest['tasks']+[t for c in manifest['checkpoints'] for k in ('local_sources','task_validation') for t in c[k]]
    ids=[t['id'] for t in all_tasks]
    if len(ids)!=len(set(ids)):raise ValueError('training/development task leakage')


def remaining(ledger):
    """Read the existing global budget without clearing unresolved reservations."""
    import sqlite3
    from contextlib import closing
    ledger=Path(ledger).resolve()
    if not ledger.is_file():raise ValueError('existing ablation ledger required')
    with closing(sqlite3.connect(ledger.as_uri()+'?mode=ro',uri=True)) as db:
        limits=dict(db.execute('SELECT name, amount FROM limits').fetchall())
        if limits.get('total')!=100 or limits.get('bucket:ablation')!=100:
            raise ValueError('existing 100 CNY ablation ceiling required')
        rows=db.execute('SELECT status, COUNT(*), SUM(charge) FROM calls GROUP BY status').fetchall()
    return rows
