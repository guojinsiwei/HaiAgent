from delta_live import *
if __name__=='__main__':
    os.umask(0o077)
    checkroute()
    contract()
    wire.EXP=EXP+'/delta01/screen'
    twins.p=read(twins.D/'design.json')
    jobs=read(DROOT/'twins'/'design.json')['spec']['jobs']
    def check(i):
        j=jobs[10+i];ctx,inp=base(j)
        cfg=mkplan()['config']
        if i in (0,1):cfg.update(group='normal',model='deepseek-v4-flash-0731',returned=None)
        c=Client(DROOT/'screen'/str(i),'delta_screen',j['target'],cfg,cap=.31)
        try:
            c.ask(ctx,.3,0,'twins_early',64,retries=0)
            v=c.ask(plan_messages(inp),.3,1,'semantic_planner',4096,retries=0)
            print(i,node_call('delta_planner.mjs',dict(**inp,text=v))['ok'],flush=True)
        except Exception as e:print(i,redact(e),flush=True)
    with cf.ThreadPoolExecutor(4)as pool:list(pool.map(check,range(4)))
