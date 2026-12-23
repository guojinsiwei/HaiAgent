"""Build the isolated R8 runtime. Never edit an ancestor or a live campaign."""
from pathlib import Path
from hashlib import sha256
import os, json
from delta2_evo.datasets.build import digest
from build7 import replace

root=Path.cwd()
base=root.parent/'delta-r71-20261216'
fixtures=root.parent/'delta-r611-wave2-20261216'
source='e324253d9b8419f4ddf220e13fffc81b464f2bd3f743594b0f267237467bbe28'

def runtime(path):
    return digest({p.name:sha256(p.read_bytes()).hexdigest() for p in (path/'frozen_delta').glob('*.mjs')})

def put(name,body):
    p=root/name
    assert p.resolve()==p and p.parent in (root,root/'frozen_delta')
    p.write_text(body)

def build():
    os.umask(0o077)
    assert root==Path('/mnt/data3/surf3/delta-r8-20261216')
    assert not any((root/p).exists() for p in ('campaign.json','runs','controller.pid'))
    assert runtime(base)==source and json.loads((root/'origin8.json').read_bytes())['base']==str(base)
    for name in ('plugin','full-integration','semantic-planner'):
        fn='frozen_delta/'+name+'.mjs'
        put(fn,replace((base/fn).read_text(),"'./explore.mjs'","'./online.mjs'"))
    put('frozen_delta/online.mjs',(root/'online.mjs').read_text().replace('../Delta_R7/','./'))
    put('deployed.test.mjs',replace((root/'online.test.mjs').read_text(),"'./online.mjs'","'./frozen_delta/online.mjs'"))
    current=runtime(root)
    assert len(list((root/'frozen_delta').glob('*.mjs')))==52
    loader=replace((base/'pair-loader.mjs').read_text(),source,current)
    loader=replace(loader,'frozen?51:56','frozen?52:56')
    loader=replace(loader,"!['opening','context'].includes(p.r7.at)",
        "p.r7.at!=='context' || p.expected!=='native' || !['continue','contrast','deepen','learned'].includes(p.r7.arm) || !/^[a-f0-9]{64}$/.test(p.r7.generation)")
    put('pair-loader.mjs',loader)
    put('adapter.py',replace((base/'adapter.py').read_text(),source,current))
    put('real_forks.py',(fixtures/'real_forks.py').read_text())
    test=(fixtures/'preflight_g2.py').read_text()
    test=replace(test,"return digest(c['task'])[:16]","return digest([c['task'],c['policy']])[:20]")
    test=replace(test,"'learn61.py'","'learn61.py','frozen_delta/online.mjs','frozen_delta/semantic.mjs','frozen_delta/explore.mjs','pool8.mjs','pool8.py','learn8.py','plan8.py'")
    test=replace(test,"        data.update(ok=True,", """        check('r7' not in t and not any(e['event']=='r7_decision' for e in lines(next((a/'kz').glob('*.jsonl')))),'intervention before context')
        data.update(ok=True,""")
    put('preflight_g2.py',test)
    print('source',current)

if __name__=='__main__':build()
