"""Probe the official evaluator on an empty model patch. No expected answer is used."""
from pathlib import Path
import sys,json,concurrent.futures,os
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import env_swe
from evaluator.official import material
def run(r):
    result=env_swe.grade(r,'',Path(__file__).resolve().parent/'controls'/r['task'])
    print(r['task'],json.dumps({k:v for k,v in result.items() if k not in ('task','commit','report_sha256','patch_sha256','grade_id','image_id','verifier')}),flush=True)
if __name__=='__main__':
    os.umask(0o077)
    rows=json.loads(env_swe.TASKS.read_text())
    available=[r for r in rows if material(r)]
    print('official verifier availability',len(available),'of',len(rows),flush=True)
    wanted=set(sys.argv[1:])
    rows=available if '--all' in wanted else [r for r in available if r['task'] in wanted]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:list(pool.map(run,rows))

