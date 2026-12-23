"""Hardware and patch-collection smoke test. No model or benchmark grader."""
import sys, json, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import env_swe
def smoke(r):
    with env_swe.World(r,'smoke') as w:
        assert w.patch()==''
        result=w.step('test "$CONDA_DEFAULT_ENV" = testbed && test "$PWD" = /testbed && python -V && echo proof > _world_smoke.txt')
        assert result['returncode']==0,result
        assert w.step('cat _world_smoke.txt')['output'].strip()=='proof'
        assert w.step('exit 19')['returncode']==19
        change=w.patch()
        assert 'diff --git a/_world_smoke.txt b/_world_smoke.txt' in change and '+proof' in change
        if r['task']=='psf__requests-1142':
            assert w.step('sleep 4',1)['returncode']==124
        print(r['task'],'ok',flush=True)
if __name__=='__main__':
    rows=json.loads(env_swe.TASKS.read_text())
    if '--all' not in sys.argv:rows=list({x['repo']:x for x in rows[:6]}.values())
    with ThreadPoolExecutor(2) as pool:list(pool.map(smoke,rows))

