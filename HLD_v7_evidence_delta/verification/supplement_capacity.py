"""Reserve RelayCore capacity for already running surf3 campaigns."""
from pathlib import Path
import json

ROOT=Path(__file__).resolve().parent
BASE='tb2-delta-recuris-paired36-relaycore-20261206-surf3'


def supplement_request_cap():
    if not ROOT.name.startswith(BASE):
        return 2
    used=0
    for suffix, cap in (('',2),('-tail-repair1',1),('-tail-fix2',1),('-late',1)):
        owner=ROOT.parent/(BASE+suffix)
        try:
            health=json.loads((owner/'health.json').read_bytes())
        except (OSError,ValueError):
            continue
        if health.get('state') in ('drained','finished'):
            continue
        if suffix=='' and (owner/'SOURCE-DRAINED').exists():
            cap=4
        used+=cap
    return max(0,min(2,4-used))
