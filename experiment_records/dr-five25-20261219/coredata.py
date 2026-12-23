import sys, tempfile, subprocess, os, json, traceback
from prepare import P,H,B,F,L,O,V,sha,digest,read,dump
from concurrent.futures import ThreadPoolExecutor
def paths():
    os.chdir(L)
    sys.path[:0]=[str(L),str(L/'ops'),str(L/'finish'),str(F),str(F/'repair'),str(H)]
paths()
from swe import adapter_swe as swe
swe.VERIFIED=('pydata__xarray-7229','pylint-dev__pylint-7080','sympy__sympy-20438','pytest-dev__pytest-7432','pydata__xarray-4075')
def svrows():
    return [swe.one('sweverified',task) for task in swe.VERIFIED]
def awrows():
    import app_plan
    from delta2_evo.deployment import launch
    data=launch.META['app_data']
    image=app_plan.image_id(launch.META['app_image'])
    assert image==app_plan.IMAGE
    seen={r['row']['group'] for r in read(V/'checked.json')['jobs']}
    seen.update(x['group'] for x in read(B/'delta-evo-r11-20261217/inventory11.json')['rows'])
    candidates=app_plan.members(data,'test_normal')-app_plan.members(data,'train')
    assert len(candidates)==168
    rows=[]
    for t in sorted(candidates,key=lambda t:digest([H.name,t])):
        g='appworld:'+t.rsplit('_',1)[0]
        if g in seen:continue
        seen.add(g)
        assert (data/'tasks'/t/'ground_truth/evaluation.py').is_file()
        rows.append(dict(id='appworld:'+t,benchmark='appworld',group=g,task=t,split='validation',
             sourceSplit='test_normal',image_id=image,workdir='/app',spec=sha(data/'tasks'/t/'specs.json')))
        if len(rows)==5:break
    return rows
def offline(row):
    name=row['task']
    a=L/'offline'/name
    if (a/'verified.json').exists():
        assert read(a/'verified.json')['row']==row
        return
    a.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=a) as tmp:
        d=P(tmp)
        def mock(spec):
            p=subprocess.run(['docker','run','--rm','--pull','never','--read-only','--tmpfs','/tmp:rw,nosuid,nodev,mode=1777',
                *spec['dockerArgs'],'--entrypoint','/bin/bash',spec['image'],'-ec','test -s EVO_TASK.md && test -s /opt/evo-base/index; git rev-parse HEAD'],timeout=60,capture_output=True)
            p.check_returncode()
            return True
        try:
            result=swe.evaluate(row,dict(task=row['id'],benchmark=row['benchmark'],experiment='offline'),d/'audit',d/'case',mock)
            assert result['score']==0 and (d/'audit/model.patch').stat().st_size==0
            dump(a/'verified.json',dict(row=row,result=result))
            print('CHECKED',name,flush=True)
        except Exception:
            (a/'error.txt').write_text(traceback.format_exc())
            print('ERROR',name,flush=True)
            raise
if __name__=='__main__':
    os.umask(0o077)
    assert not (L/'launched').exists()
    aw=awrows()
    data=(L/'assets/assets/data').resolve()
    print([(x['task'],read(data/'tasks'/x['task']/'specs.json')['instruction'][:80]) for x in aw])
    sv=svrows()
    prior={r['row']['id'] for r in read(V/'checked.json')['jobs']}
    assert len(aw)==len(sv)==5 and not prior.intersection(x['id'] for x in sv+aw)
    dump(H/'appworld.json',aw)
    print('Verified tasks',[r['task'] for r in sv])
    with ThreadPoolExecutor(3) as pool:list(pool.map(offline,sv))
    dump(H/'sweverified.json',sv)
