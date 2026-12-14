"""Share the four provider slots while the preceding Monitor batch drains."""
import json
from pathlib import Path


def supplement_request_cap():
    previous = Path(__file__).resolve().parent.parent / 'tb2-delta2-monitor12-20261213'
    try:
        rows = json.loads((previous/'admissions.json').read_bytes())['rows']
    except (OSError, ValueError, KeyError):
        return 0
    if len(rows) != 24:
        return 0
    unfinished = sum(row['state'] not in ('done', 'engineering_failure', 'historical') for row in rows)
    return max(0, 4 - unfinished)
