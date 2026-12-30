"""Only public task text, prefix up to the cut and the selected cross-task memory enter DSH."""
import host
from infra_tb import save,read,sha,serial
from pathlib import Path
import re
B=Path(__file__).resolve().parent
def build():
    items={pt['task']:pt for m in host.METHODS.values() for pt in m.build()}
    pinned={'cancel-async-tasks':32,'b6d1104_1':25,'large-scale-text-editing':40,'cs61_fa24_hog':93,'circuit-fibsqrt':15}
    order=list(pinned)
    if any(pt['cut']!=pinned[t] or pt['source']['score']!=0 for t,pt in items.items()):
        raise ValueError('unverified original grade or checkpoint')
    if set(items)!=set(order) or len(set(p['id'] for p in items.values()))!=5:
        raise ValueError('target drift')
    for p in items.values():
        if not p['records'] or not p['instruction'] or re.search(rb'(?i)\bsk-[a-z0-9_-]{16,}|BEGIN [A-Z ]*PRIVATE KEY|Bearer [a-z0-9_.-]{20,}',serial([p['records'],p['instruction']])):
            raise ValueError('check public prefix '+p['task'])
    return [items[t] for t in order]

if __name__=='__main__':
    pts=build()
    out=B/'targets.json'
    if out.exists() and read(out)!=pts:raise ValueError('frozen cut conflict')
    save(out,pts)
    print([(p['benchmark'],p['task'],p['cut'],len(p['records']),sha(serial(p['records']))[:12]) for p in pts])
