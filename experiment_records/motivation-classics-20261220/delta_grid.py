from delta_common import *
d=DROOT/'grid'
wire.EXP=EXP+'/delta01/protocol'
bare=[dict(role='system',content='Reply with one word only.'),dict(role='user',content='Pick any English noun. No punctuation.')]
def job(z):
    i,(g,m,api,x)=z
    c=Client(d/str(i),'delta_protocol','mode-check',dict(path=api,model=m,group=g,extra=x),cap=.45)
    try:
        c.ask(bare,.3,0,'mode_check',64,retries=0)
        c.ask(bare,1.2,1,'mode_check',64,retries=0)
    except Exception as e:pass
    print(i,g,m,api,[(r['event'],r.get('error','')[:40],r.get('model_returned'),(r.get('usage')or{}).get('completion_tokens'))for r in map(json.loads,c.journal.read_bytes().splitlines())if r['event']!='start'],flush=True)
if __name__=='__main__':
    os.umask(0o077)
    checkroute()
    m='deepseek-v4.1-flash';x=dict(reasoning_effort='none')
    cases=[('stable',m,CHAT,{}),('stable',m,MSG,{}),('stable','deepseek-flash',CHAT,x),('stable',m+'-1214',CHAT,x),('stable',m,CHAT,dict(enable_thinking=False)),('stable',m,CHAT,x),('normal',m,CHAT,x),('normal',m+'-1214',CHAT,x)]
    with cf.ThreadPoolExecutor(5)as pool:list(pool.map(job,enumerate(cases)))
