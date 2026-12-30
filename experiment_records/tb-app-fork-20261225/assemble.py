from pathlib import Path
import re,json
B=Path(__file__).resolve().parent
G=B.parent/'gym-fork20-20261225'
H=B.parent/'hard-fork-relay-20261224'
M=B.parent/'mixed-fork-relay-75-20261224'
T=B.parent/'tb-fork-relay-20261224'
D=B/'release'
D.mkdir(exist_ok=True)
def get(f,p=G):return (p/f).read_text(encoding='utf-8-sig')
def put(f,s):(D/f).write_bytes(s.encode())
for f in 'conditions.mjs route.yml settings200.py infra_tb.py limit200.py decision_feedback.py official_client.py official_route.py sse_merge.py'.split():put(f,get(f))
put('worker.mjs',get('worker.mjs').replace("{swegym:'/testbed'}","{tb21:'/app',appworld:'/app'}").replace("job.benchmark!=='swegym'||workspace!=='/testbed'","!['tb21','appworld'].includes(job.benchmark)||workspace!=='/app'"))
put('fork_gate.py',get('fork_gate.py').replace("job['benchmark']=='swegym'","job['benchmark'] in ('tb21','appworld')"))
s=get('host.py',H)
s=s[:s.index('import mixed_tb')]+"""import tb_points,app_points
METHODS={'tb21':tb_points,'appworld':app_points}

"""+s[s.index('def execute'):]
put('host.py',s.replace('mix75-','tba25-').replace("'DELTA2_REVIEW':'isolated',","'DELTA2_REVIEW':'isolated','DELTA2_VALIDATION_ID':job['experiment'],'HLD_PLANNER_PROTOCOL':'3','NARB_DISABLE_NATIVE_CACHE':'1',"))
put('tb_hard.py',get('mixed_tb.py',H))
put('tb_mid.py',get('mixed_tb.py',M))
early=get('points_tb.py',T)
put('tb_early.py',early[:early.index('POINTS = (')]+"POINTS = (\n"+early[early.index('    ("raman-fitting"'):early.index('    ("merge-diff')]+early[early.index(')\n\n\ndef check'):early.index('def build()')])
orig=get('host.py',T)
put('path_tb.py',"""import importlib.util
from infra_tb import ROOT,read,save,sha
from fork_gate import require
from delta2_evo.datasets.host import bind
"""+orig[orig.index('from delta2_evo.datasets.host import invoke'):orig.index('def execute')].replace("int(t not in ('gcode-to-text','path-tracing'))","1")+"""
def run(point,job,d,solve,offline):
    m,row=resolve(point)
    work=d/'scratch/work'
    work.mkdir(parents=True)
    m._tb._prepare(row,work)
    require(m._tb.tree(work)==point['initial_sha'] and (work/'EVO_TASK.md').read_text()==point['instruction'],'path workspace')
    save(d/'audit/restored.json',dict(point=point['id'],public_state=m._tb.tree(work)))
    invoke(solve,job,row['image_id'],['--network','none',*bind(work,'/app',False)],'/app')
    require(not offline or m._tb.tree(work)==point['initial_sha'],'offline mutation')
    return grade(d,point)
"""+orig[orig.index('def grade('):])
put('tb_points.py',"""import tb_hard,tb_mid,tb_early,path_tb
def build():
    hard=tb_hard.build()
    mid=next(p for p in tb_mid.build() if p['task']=='log-summary-date-ranges')
    early=tb_early.point(*tb_early.POINTS[0])
    return hard+[mid,dict(early,benchmark='tb21')]
def run(pt,*args):
    if pt['task']=='raman-fitting':return path_tb.run(pt,*args)
    return (tb_hard if pt['task'] in tb_hard.RESTORE else tb_mid).run(pt,*args)
""")
put('app_hard.py',get('mixed_app.py',H))
s=get('mixed_app.py',M).replace('from two real failures','from real failures')
s=s.replace('POINTS = {',"""POINTS = {
    'ff58e36_2': ('ed9836764e44dadbb313',11,(2,3),'91fcf87ca87fc62504955df46b2cdb4cdc8082e7ab1c51faef93497bc34c629d'),
    '042a9fc_3': ('c0012c5ebaff3671bc83',14,(1,2),'cf8b4b45d7a5512e16f508aa5e9fc4cd004c5b5042b8c94df216274b552402df'),
    'd18139b_2': ('ce34ee4dbd29b34cc53a',11,(2,),'04f845c602a56c66f5ae7eb2a77857920508f0cda24777b8af68403e6cea65a8'),
""").replace("PROBES = {",r"""PROBES = {'ff58e36_2':DOCS,'042a9fc_3':DOCS+"print('SPOTIFY', dir(apis.spotify)[:20])\n",
          'd18139b_2':'from api_docs import api_docs\napi_docs.show_app_descriptions()\n',
          """).replace("'module is not allowed: apis' in records","('module is not allowed: api_docs' if task=='d18139b_2' else 'module is not allowed: apis') in records")
put('app_base.py',s)
put('app_points.py',"""import app_base,app_hard
def build():
    h=app_base.adapter()
    return app_hard.build()+[app_base.point(t,h) for t in app_base.POINTS if t not in app_hard.POINTS]
def run(pt,*args):
    return (app_hard if pt['task'] in app_hard.POINTS else app_base).run(pt,*args)
""")
put('bank.py',"NEW="+repr(json.loads(get('match.json',B)))+"\n"+get('memory.py',B))
s=get('foundation.py').replace('gym_bank, mixed_gym as env','bank,tb_points,app_points').replace('from pregrade import check','')
s=s[:s.index(' for p in [B,ROOT')]+""" for p in [B,ROOT,ROOT/'gym-fork20-20261225']:
  handle=(p/'campaign.lock').open('a');fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB);handles.append(handle)
 require(B==Path.cwd()==ROOT/'tb-app-fork-20261225' and not gate.held(),'scope/hold')
 return handles
def restart():
 tb=tb_points.build();ap=app_points.build()
 pts=[p for pair in zip(tb,ap) for p in pair]
 require(len(tb)==len(ap)==5 and len({p['task']for p in pts})==10 and all(p['source']['score']==0 and p['records'] for p in pts),'invalid cohort')
 return json.loads(serial(pts))
def build(pts):
 mem,evidence=bank.build(pts)
"""+s[s.index(' plan=dict(experiment'):]
s=s.replace("benchmark='swegym',cfg=","benchmark='tb21-appworld',cfg=").replace("benchmark='swegym',workspace='/testbed'","benchmark=p['benchmark'],workspace='/app'").replace("prior=summary['prior']","prior=summary['score']")
put('foundation.py',s.split('if __name__')[0])
s=get('campaign.py').replace('SWE-Gym stratum','TB2.1/AppWorld comparison')
s=s[:s.index('def select()')]+'def select():return restart()\n\n'+s[s.index('def validate(plan)'):]
s=s.replace(')==20 and len(plan',')==10 and len(plan').replace("len(proof['observations'])==20","len(proof['observations'])==10").replace('==300','==150').replace('jobs=300','jobs=150')
s=s.replace("build([prior(p['task']) for p in frozen['points']])","build(restart())").replace('  env.boot(p)\n','')
s=s[:s.index("  require(g['point']")]+"""  require(g['id']==pt['benchmark']+':'+pt['task'] and g['score']==r['score'] in (0,1)
     and g['image_id']==pt['image'] and g['initial_sha']==pt['initial_sha']
"""+s[s.index("     and r['observations']"):]
put('campaign.py',s.replace('dict(g,arm=a','dict(g,point=k,benchmark=pt["benchmark"],arm=a'))
s=get('progress.py').replace('20 x 3 x 5','10 x 3 x 5').replace(" and not g['prior'] and not g['offline']","")
put('progress.py',re.sub(r"   assert g\['patch_sha256'\].*","   assert g['score']==get(d/'audit/official.json')['score']",s))
for f in D.glob('*.py'):compile(f.read_bytes(),str(f),'exec')
print('assembled',len(list(D.iterdir())))
