"""Non-billable, isolated preflight using a fresh scratch dataset."""
import os,sys,json,tempfile,subprocess as sp
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .reviewer import reviewer
from .launch import ROOT,STUDY,META
from ..datasets.host import bind,appworld,swegym

def probe(job):
    root=Path(tempfile.mkdtemp(dir=ROOT,prefix='probe-'))
    workspace=root/'work'
    def check(spec):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            folder=Path(tmp)
            with reviewer(spec,folder,root):
                command=['docker','run','--rm',*spec['dockerArgs'],
                    *bind(ROOT/'delta2_evo/src','/opt/delta2_evo/src'),
                    *bind(ROOT/'delta2_evo/verification','/opt/delta2_evo/verification'),
                    *bind(ROOT/'assets/node','/opt/node'),*bind(folder,'/run/evo'),
                    '-e','DELTA2_REVIEW=isolated','-e','KZ_APPWORLD='+('1' if spec['workspace']=='/app' else '0'),
                    spec['image'],'/opt/node/bin/node','/opt/delta2_evo/verification/container-check.mjs']
                sp.run(command,check=True,timeout=420)
        codes=[json.loads(x)['code'] for x in (root/'review-execution.jsonl').read_text().splitlines()]
        if codes!=[1,1,0]:raise RuntimeError(codes)
        print('PASS',job['task'],spec['image'][:19],codes,flush=True)
        return True
    if job['benchmark']=='appworld':
        def public(spec):
            (workspace/'probe.py').write_text("assert apis.api_docs.show_app_descriptions()\nprint('api-check-ok')\n")
            return check(spec)
        appworld(job['task'].split(':')[1],job,root,public,META['app_data'],META['app_image'])
    else:
        class ProbeComplete(Exception):pass
        def public(spec):
            with (workspace/'test_probe.py').open('x') as f:
                f.write('def test_boundary():\n    assert sorted([])==[]\n')
            check(spec)
            raise ProbeComplete
        try:
            swegym(job['task'].split(':')[1],job,root,public,META['gym_parquet'])
        except ProbeComplete:
            pass

if __name__=='__main__':
    os.umask(0o077)
    import importlib
    importlib.import_module('delta2_evo.deployment.continue').install_prep()
    jobs=json.loads((STUDY/'pending.json').read_text())
    selected=[next(j for j in jobs if j['benchmark']=='appworld')]+[j for j in jobs if j['benchmark']=='swegym']
    if len(sys.argv)>1:selected=[j for j in selected if sys.argv[1] in j['task']]
    with ThreadPoolExecutor(3) as pool:
        futures=[pool.submit(probe,j) for j in selected]
        for j,f in zip(selected,futures):
            if f.exception():print('FAIL',j['task'],str(f.exception())[:150])
        for f in futures:f.result()
    print('PREFLIGHT_OK',len(selected))
