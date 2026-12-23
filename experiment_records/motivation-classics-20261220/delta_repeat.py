from delta_common import *
import twins
from delta_twins import base
wire.EXP=EXP+'/delta01/stability'
twins.p=read(twins.D/'design.json')
j=read(DROOT/'twins'/'design.json')['spec']['jobs'][1]
ctx,inp=base(j)
req=node_call('delta_planner.mjs',inp)
planner=[dict(role='system',content=req['system']),dict(role='user',content=serial(req['payload']).decode())]
d=solved('fixed',j['target'])
first=next(r for r in map(json.loads,(d/'calls.jsonl').read_bytes().splitlines()) if r['event']=='ok')
act=read(d/'exchanges'/(first['uid']+'.json'))['body']['messages']
def check(jb):
    name,g,m,t=jb
    cfg=mkplan()['config'];cfg.update(group=g,model=m,returned=m)
    tag=g+'-'+m+'-'+name
    c=Client(DROOT/'stability'/tag,'delta_check',j['target'],cfg,cap=.4)
    try:c.ask(dict(plan=planner,low=act,high=act,read=ctx)[name],t,0,name,2048 if name=='plan' else 384,retries=0)
    except Exception as e:pass
    row=json.loads(c.journal.read_bytes().splitlines()[-1])
    print(tag,row.get('error','ok')[:65],row.get('usage'),flush=True)
if __name__=='__main__':
    os.umask(0o077)
    checkroute()
    m='deepseek-v4.1-flash'
    jobs=[(k,g,v,1.2 if k=='high' else .3)for g,v in [('normal',m+'-1214'),('stable',m)]for k in ['plan','low','high','read']]
    with cf.ThreadPoolExecutor(8)as pool:list(pool.map(check,jobs))
