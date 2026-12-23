"""Run once in the staged copy. Only edit the environment and transport bindings."""
from pathlib import Path
from hashlib import sha256
import sys,os
import experiment10 as ex
from engine import ROOT,read,digest,check,save
os.umask(0o077)
home=Path('/mnt/data3/surf3/delta-five-20261217')
check(ROOT==home/'core' and Path.cwd()==ROOT and not (ROOT/'campaign.json').exists(),'wrong root')
ref=home.parent/'delta-evo-r11-16-20261217'
base=read(ref/'campaign.json')
original=ex.train.inputs
def staged():
    pins=original()
    pins['hashes'].pop('configure.py')
    return pins
ex.train.inputs=staged
check(base['source']==ex.signature() and base['evolution']==digest(read('evolved11.json')),'staged source drift')
expected={'appworld':'/app','tb21':'/app','longcli':'/app','sweverified':'/testbed','swepro':'/app'}
old='gpt-6.2-sol'
new='gpt-6.1-terra'
def sub(rel,old,new,n=1):
    p=ROOT/rel
    s=p.read_text()
    check(s.count(old)==n,rel+' pattern drift: '+str(s.count(old)))
    p.write_text(s.replace(old,new))
for f in ('delta2_evo/infra/stream.mjs','delta2_evo/profiles/tb2-gpt.json','delta2_evo/deployment/route.yml',
          'pair-check.mjs','pair-loader.mjs','relay10.py'):
    sub(f,old,new)
# The original guard, signed input files and agent directories remain unchanged.
sub('pair-loader.mjs',"['appworld','swegym'].includes(job.benchmark)",repr(list(expected))+".includes(job.benchmark)")
sub('pair-loader.mjs',"(process.env.KZ_APPWORLD==='1'?'/app':'/testbed')","({"+','.join(k+":'"+v+"'" for k,v in expected.items())+"})[process.env.EVO_DOMAIN]",2)
sub('pair-loader.mjs',"process.env.HLD_PLANNER_PROTOCOL!=='3'","process.env.EVO_DOMAIN!==job.benchmark||process.env.HLD_PLANNER_PROTOCOL!=='3'")
sub('engine.py',"('/app' if app else '/testbed')",repr(expected)+"[job['benchmark']]")
sub('delta2_evo/datasets/host.py','datasets/train.txt','datasets/test_normal.txt')
sub('delta2_evo/datasets/host.py','not an installed AppWorld train task','not an installed AppWorld test_normal task')
sub('delta2_evo/deployment/launch.py',"env={**spec['environment'],","env={**spec['environment'],'EVO_DOMAIN':job['benchmark'],")
sub('delta2_evo/deployment/launch.py','7200-job["prefix_seconds"]','(3000 if job["benchmark"]=="swepro" else 7200)-job["prefix_seconds"]')
sub('delta2_evo/deployment/launch.py',"if not offline:raise RuntimeError('provider or time limit stop')",
    """if not offline and job["benchmark"]=="swepro" and not (directory/'provider-stop.json').exists():
                        (directory/'sandbox-timeout').write_text('3000')
                        break
                    if not offline:raise RuntimeError('provider or time limit stop')""")
sub('delta2_evo/deployment/launch.py',"if p.returncode or (directory/'provider-stop.json').exists():",
    "if (p.returncode and not (job['benchmark']=='swepro' and (directory/'sandbox-timeout').is_file())) or (directory/'provider-stop.json').exists():")
files=['host/solver.mjs','infra/responses.mjs','infra/stream.mjs','profiles/tb2-gpt.json','profiles/v2.json','package.json']
worker=digest([sha256((ROOT/'delta2_evo'/f).read_bytes()).hexdigest() for f in files])
sub('adapter.py',ex.engine.WORKER,worker)
sub('adapter.py',"(infra/'pair-stream.mjs').write_bytes(stream.encode())","(infra/'pair-stream.mjs').write_bytes(stream.replace('"+old+"','"+new+"').encode())")
save('binding.json',dict(domains=expected,original=base['source'],worker=worker,model=new,baseline=base['baseline'],
     candidate=base['candidate'],evolution=base['evolution'],base_campaign=digest(base)))
print('CONFIGURED',new,worker)
