from delta_common import *
from delta_twins import base,twins
import concurrent.futures as cf
if __name__=='__main__':
    os.umask(0o077)
    guard=singleton('delta-protocol')
    wire.EXP=EXP+'/delta01/checks'
    twins.p=read(twins.D/'design.json')
    j=read(DROOT/'twins'/'design.json')['spec']['jobs'][0]
    ctx,inp=base(j)
    plan=node_call('delta_planner.mjs',inp)
    m=[dict(role='system',content=plan['system']),dict(role='user',content=serial(plan['payload']).decode())]
    bare=[dict(role='system',content='Reply with one word only.'),dict(role='user',content='Pick any English noun. No punctuation.')]
    d=solved('fixed',j['target'])
    first=next(r for r in map(json.loads,(d/'calls.jsonl').read_bytes().splitlines()) if r['event']=='ok')
    act=read(d/'exchanges'/(first['uid']+'.json'))['body']['messages']
    path=DROOT/'checks'
    if (ROOT/'HOLD').exists():
        assert (ROOT/'HOLD').read_text().strip()=='delta01-mode-review'
        assert 'drained' in (ROOT/'delta_twins.log').read_text().splitlines()[-1]
        (ROOT/'HOLD').rename(DROOT/'hold-resolved')
    checkroute()
    specs=[('plain',bare,96,{}),('act',act,512,{}),('readout',ctx,64,{}),('plan',m,1536,{}),
           ('plan_direct',[dict(m[0],content=m[0]['content']+'\nRespond directly with the JSON object, without a reasoning trace.'),m[1]],1536,{}),
           ('plan_flags',m,1536,dict(enable_thinking=False,reasoning={'effort':'none'},chat_template_kwargs=dict(enable_thinking=False)))]
    def probe(s):
        tag,msg,n,extra=s;cfg=mkplan()['config'];cfg['extra'].update(extra)
        c=Client(path/tag,'delta_check',j['target'],cfg,cap=.4)
        try:c.ask(msg,.3,0,tag,n,retries=0)
        except Exception as e:print(tag,redact(e))
        row=json.loads(c.journal.read_bytes().splitlines()[-1])
        print(tag,row['event'],row.get('usage'),row.get('model_returned'),flush=True)
    with cf.ThreadPoolExecutor(5) as pool:list(pool.map(probe,specs))

