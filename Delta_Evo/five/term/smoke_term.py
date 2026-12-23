"""Execute the actual graders on untouched starter workspaces, with no model."""
from concurrent.futures import ThreadPoolExecutor
import json
import sys
import traceback
from pathlib import Path
from adapter_term import HERE,catalog,evaluate,bind,docker,require

ROOT=HERE.parents[1]/'delta-evo-r11-16-20261217'

def run(row):
    root=HERE/sys.argv[1]/row['task']
    root.mkdir(parents=True)
    audit=root/'audit'
    audit.mkdir()
    def probe(spec):
        print(row['id'],'solver',docker('run','--rm',*spec['dockerArgs'],
            *bind((ROOT/'assets/node').resolve(),'/opt/node'),spec['image'],'bash','-ec',
            'test "$(id -u)" != 0; test -s EVO_TASK.md; touch .worktest && rm .worktest; /opt/node/bin/node --version'
            ).decode().strip(),flush=True)
        return True
    try:
        result=evaluate(row,dict(task=row['id'],experiment='offline',benchmark=row['benchmark']),
                        audit,root/'scratch',probe)
        (root/'smoke.json').write_text(json.dumps(dict(result=result,row=row),indent=2))
        print(row['id'],'graded',result['score'],result.get('f2p',result.get('tests')),flush=True)
        return True
    except Exception:
        (root/'error.log').write_text(traceback.format_exc())
        print(row['id'],'ERROR',traceback.format_exc().splitlines()[-1],flush=True)
        return False

if __name__=='__main__':
    rows=[r for r in catalog() if not sys.argv[2:] or r['task'] in sys.argv[2:]]
    with ThreadPoolExecutor(max_workers=3) as pool:
        result=list(pool.map(run,rows))
    require(rows and all(result),'preflight failed')
