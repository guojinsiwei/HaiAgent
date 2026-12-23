from delta_common import *
from delta_twins import base,twins
M='deepseek-v4.1-flash-1214'
def config():
    return {**mkplan()['config'],'group':'normal','model':M,'returned':M}
def contract():
    unpack=wire.unpack
    def checked(x,path):
        result,stat=unpack(x,path)
        if stat['completion']>len(result.encode())+14:raise Fault('unaccounted output tokens')
        return result,stat
    wire.unpack=checked
def plan_messages(inp):
    req=node_call('delta_planner.mjs',inp)
    return [dict(role='system',content=req['system']),dict(role='user',content=serial(req['payload']).decode())]
if __name__=='__main__':
    os.umask(0o077)
    checkroute()
    contract()
    wire.EXP=EXP+'/delta01/validation'
    twins.p=read(twins.D/'design.json')
    jobs=read(DROOT/'twins'/'design.json')['spec']['jobs']
    def check(i):
        j=jobs[i];ctx,inp=base(j)
        cfg=config()
        c=Client(DROOT/'validation'/str(i),'delta_validation',j['target'],cfg,cap=.20)
        try:
            v=c.ask(plan_messages(inp),.3,0,'semantic_planner',4096,retries=0)
            view=node_call('delta_planner.mjs',dict(**inp,text=v))
            print(i,view['ok'],len(v),view.get('error','')[:80],flush=True)
        except Exception as e:print(i,redact(e),flush=True)
    with cf.ThreadPoolExecutor(4)as pool:list(pool.map(check,[3,5,7,8]))

