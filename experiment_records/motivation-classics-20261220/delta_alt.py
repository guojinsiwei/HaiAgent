from delta_live import *
if __name__=='__main__':
    os.umask(0o077);checkroute();contract()
    wire.EXP=EXP+'/delta01/directchecks'
    twins.p=read(twins.D/'design.json')
    j=next(x for x in twins.p['jobs'] if x['arm']=='bank')
    ctx,inp=base(j)
    for k,cfg in enumerate([{**config(),'path':MSG,'extra':{}},{**config(),'model':'deepseek-chat','returned':None},{**config(),'extra':{'enable_thinking':False,'reasoning_effort':'none','chat_template_kwargs':{'enable_thinking':False}}}]):
        c=Client(DROOT/'directchecks'/str(k),'direct_check',j['target'],cfg,cap=.46)
        try:
            for ix,temp in enumerate((.3,1.2,.3)):
                msg=ctx if ix<2 else plan_messages(inp)
                v=c.ask(msg,temp,ix,'direct_choice'if ix<2 else 'direct_plan',64 if ix<2 else 4096,retries=0)
                print(k,ix,len(v),node_call('delta_planner.mjs',dict(**inp,text=v))['ok'] if ix==2 else 'ok',flush=True)
        except Exception as e:print(k,redact(e),flush=True)

