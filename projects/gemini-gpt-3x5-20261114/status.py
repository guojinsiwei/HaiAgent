"""Report current experiment progress. OSWorld counts use the verified UUID heldout split."""
import collections
import json
from pathlib import Path
import time

from verified_status import BENCH, read, scan_workers, verified

root=Path(__file__).resolve().parent
groups=collections.defaultdict(collections.Counter)
workers=scan_workers(root)
started=set()
now=time.time()
# Preserve the historical WebGames/VAB series and field names from this entry.
for case in (root/'runs').glob('*/*/*/*'):
    key=tuple(case.relative_to(root/'runs').parts)
    if key[1] not in ('vab','webgames') or (case/'assigned-to-WZ7.json').exists():
        continue
    started.add(key[:3])
    c=groups[key[:2]]
    c['started']+=1
    result=read(case/'result.json')
    if result:
        score=result.get('official_score',result.get('score'))
        if type(score) in (int,float):
            c['scored']+=1
            c['success']+=int(score==1)
        else:
            c['unscored']+=1
    if key in workers:
        c['live']+=1
        events=[*case.glob('requests/*.json'),*case.glob('episode/requests/*.json')]
        confirmed=[p for p in events if read(p).get('state')=='responded']
        gui=[p for p in (case/'model-events.jsonl',case/'gui.jsonl',case/'gui-trajectory.jsonl',
                         case/'episode/guest-action-receipts.jsonl') if p.is_file()]
        try:
            if any(now-p.stat().st_mtime<300 for p in confirmed+gui):
                c['recent']+=1
        except OSError:
            pass

methods,tests=verified(root,workers,now)
total=collections.Counter()
for method,c in methods.items():
    total.update(c)
    if c['started']:
        started.add(('gpt',BENCH,method))
groups[('gpt',BENCH)]=total
print(json.dumps({'at':time.strftime('%F %T'), 'groups':{'/'.join(k):dict(c) for k,c in groups.items()},
                  'live':sum(c['live'] for (family,_),c in groups.items() if family=='gpt'),
                  'started_groups':sum(k[0]=='gpt' for k in started),'started_groups_all_models':len(started),
                  'started_groups_by_model':dict(collections.Counter(k[0] for k in started)),
                  'osworld_verified':{'model':'gpt-6.1-sol','heldout':tests,'freshness_seconds':180,
                    'recent_requires':['live','recent_model','recent_gui'],'methods':methods}},
                  ensure_ascii=False))

