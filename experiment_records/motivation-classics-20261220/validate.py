from wire import *
os.umask(0o077)
folder=ROOT/'validate'
if (folder/'checked.json').exists():print('already checked');sys.exit()
msgs=[dict(role='system',content='Reply with one word only.'),dict(role='user',content='Pick any English noun. No punctuation.')]
for i,(group,model,extra) in enumerate([
    ('normal','deepseek-v4.1-flash-1214',{'reasoning_effort':'none'}),
    ('normal','deepseek-flash',{'reasoning_effort':'none'}),
    ('normal','deepseek-v4.1-flash-1214',{'enable_thinking':False,'reasoning':{'effort':'none'},'chat_template_kwargs':{'enable_thinking':False}}),
    ('stable','deepseek-v4.1-flash',{}),
    ('stable','deepseek-v4.1-flash',{'reasoning_effort':'none'}),
    ('normal','deepseek-v4-flash-0731',{}),
    ('normal','deepseek-v4-flash-0731',{'reasoning_effort':'none'}),
]):
    cfg=dict(path=CHAT,model=model,group=group,extra=extra)
    c=Client(folder,'check','nonstudy',cfg,cap=3)
    try:
        for j,t in enumerate([.3,1.2]):
            answer=c.ask(msgs,t,i*2+j,'sampling_check',100,0)
            r=json.loads(c.journal.read_bytes().splitlines()[-1])
            print(i,model,group,t,r['model_returned'],r['stat'],r['peer'],flush=True)
            if r['stat']['completion']>len(answer.encode())+8:raise Fault('unaccounted output')
            cfg.update(returned=r['model_returned'],version=r['version'],tmax=1.2)
        save(folder/'checked.json',cfg)
        print('passed',cfg);break
    except Fault as e:
        print(i,model,group,redact(e),flush=True)
        if 'HTTP 401' in str(e) or 'HTTP 429' in str(e):break
