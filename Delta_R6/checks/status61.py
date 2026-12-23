"""Read-only audit. Pipe to venv/bin/python -B - in the deployed R6.1 root."""
import json
from collections import Counter
from pathlib import Path
from learn61 import trace


def read(p):
    return json.loads(Path(p).read_bytes())


def journal(p):
    if not p.exists():
        return []
    # The last in-progress append isn't a receipt yet.
    return [json.loads(s) for s in p.read_bytes().splitlines(keepends=True) if s.endswith(b'\n')]


def check():
    active=read('progress.json')
    print('status',active['status'],active.get('phase'),active.get('time'),active.get('errors'))
    models, roles = Counter(),Counter()
    for file in sorted(Path('runs').glob('*/child/job.json')):
        job=read(file)
        task=job['task']
        root=file.parent/'audit'
        provider=journal(root/'provider-events.jsonl')
        req={r['lease']:r for r in provider if r['event']=='request'}
        resp={r['lease']:r for r in provider if r['event']=='llm_identity'}
        settled={r['lease']:r for r in provider if r['event']=='settlement_accepted'}
        for lease,r in req.items():
            identity=resp.get(lease,{})
            key=(job['split'],r['endpoint'],r['peer'],r['requested_model'],identity.get('returned_model'),
                 identity.get('model_version'),identity.get('model_snapshot'),identity.get('system_fingerprint'))
            models[key]+=1
            roles[r['role']]+=1
        assert not (set(resp)-set(req)) and not (set(settled)-set(req))
        path=next((root/'kz').glob('*.jsonl'),None)
        events=journal(path) if path else []
        signals=trace(events)
        if not signals['requested']:
            signals={'skips':[x['skip'] for x in events if x['event']=='r6_review_opportunity' and x.get('skip')]}
        status=file.parent.parent/'outcome.json'
        z=read(status) if status.exists() else {}
        print(task,len(req),len(settled),sum(e['event']=='outcome' for e in events),
              sum(r['tokens'] for r in settled.values()),signals,z.get('status'),z.get('reason'),z.get('candidate',{}).get('score'))
    print('roles',dict(roles))
    print('identities',dict(models))


if __name__=='__main__':
    check()
