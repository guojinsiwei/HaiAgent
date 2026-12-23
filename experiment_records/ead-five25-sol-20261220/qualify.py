from deep import *
import concurrent.futures as cf
tool=dict(type='function',function=dict(name='pick',description='Submit the three items in one string.',parameters=dict(type='object',properties=dict(items=dict(type='string')),required=['items'])))
def test(tag,cfg,i,t):
    args=dict(messages=[dict(role='user',content='Choose three ordinary fruit names at random, lowercase, separated by commas. Call pick once with those names, without commentary.')],tools=[tool],max_tokens=384)
    out=H/'qualify'/tag
    result,r=call(out,dict(task='temperature_control',arm='check',role='tool_sampling',step=i,attempt=1,temperature=t),cfg,args)
    v=None
    if result and len(result['calls'])==1:
        s=json.loads(result['calls'][0]['function']['arguments']).get('items','')
        if isinstance(s,str) and s.strip():v=sha(re.sub(r'[^a-z]','',s.lower()).encode())[:16]
    print(tag,i,t,r.get('error','ok')[:65],r.get('returned'),v,r.get('tokens'),flush=True)
    return dict(index=i,t=t,output=v,uid=r['uid'])
def run(tag,cfg):
    out=H/'qualify'/tag
    out.mkdir(parents=True,exist_ok=False)
    save(out/'config.json',cfg)
    ts=[.3,1.2,0.,1.2,.3,0.,.3,1.2,0.,1.2,.3,0.,.3,1.2,0.,1.2,.3,0.]
    with cf.ThreadPoolExecutor(3)as pool:
        allrows=[]
        for k in range(0,len(ts),3):
            rows=list(pool.map(lambda i:test(tag,cfg,i,ts[i]),range(k,k+3)))
            allrows.extend(rows)
            if sum(not x['output']for x in allrows)>1:break
    counts={str(t):[r['output'] for r in allrows if r['t']==t and r['output']]for t in (0.,.3,1.2)}
    unique={k:len(set(v)) for k,v in counts.items()}
    passed=all(len(x)>=5 for x in counts.values()) and unique['1.2']>=4 and unique['1.2']>unique['0.3'] and unique['1.2']>unique['0.0']
    res=dict(tag=tag,cfg=cfg,draws=allrows,unique=unique,passed=passed)
    save(out/'result.json',res)
    print(tag,'dispersion',unique,passed,flush=True)
    return passed
if __name__=='__main__':
    conn,pr=route.connect();conn.close()
    print('pinned',pr['peer'],pr['origins'],flush=True)
    m='deepseek-v4.1-flash'
    cases=[('stable',dict(group='stable',model=m)),('dated',dict(group='normal',model=m+'-1214'))]
    for k,c in cases:
        if run(k,c):break

