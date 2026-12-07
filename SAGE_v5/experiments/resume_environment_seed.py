"""Wait for the zero-model seed-error deployment to drain, then start corrected work."""
import json
import os
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parent
OLD=Path('/data/share/lizh639/sage-v4-v5-matched93-20261125')


def alive(value):
    try:
        fields=(Path('/proc')/str(value['pid'])/'stat').read_text().split()
        return fields[21]==value['start'] and fields[2]!='Z'
    except FileNotFoundError:
        return False


def save(value):
    p=ROOT/'status.json';t=p.with_suffix('.tmp')
    t.write_text(json.dumps(value,indent=2));t.replace(p)


deadline=time.monotonic()+7200
while time.monotonic()<deadline:
    if (ROOT/'USER-STOP').exists():raise SystemExit('user stop')
    proof=json.loads((OLD/'ZERO-MODEL-SEED-ERROR.json').read_text())
    assert proof['requests']==proof['ledger_entries']==0 and (OLD/'USER-STOP').exists()
    records=[json.loads((OLD/'LAUNCHED.json').read_text())]
    records.extend(json.loads(p.read_text()) for p in (OLD/'workers').glob('*.json'))
    if not any(alive(r) for r in records):
        for p in OLD.glob('learning/**/container-intent.json'):
            receipt=p.with_name('cleanup-verified.json')
            if not receipt.exists() or not json.loads(receipt.read_text()).get('removed'):
                save(dict(state='blocked',reason='old_environment_cleanup_unverified',case=str(p.parent)))
                raise SystemExit(1)
        os.execv(sys.executable,[sys.executable,'-Bu',str(ROOT/'matched_learning.py')])
    save(dict(state='waiting_for_seed_error_cleanup',at=time.time(),old_root=str(OLD)))
    time.sleep(5)
save(dict(state='blocked',reason='old_environment_drain_timeout'))
