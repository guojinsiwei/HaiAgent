"""All rankings precede any new evaluation. Use no score or completion label."""
from pathlib import Path
import sys,os
from collections import Counter
sys.path.insert(1,str(Path(__file__).resolve().parent/'finish'))
import stream81,engine,run8,plan8
from engine import ROOT,digest,check,save,read
from run61 import key,offline,verified,freeze
RESOURCES=('continue','deepen','contrast')
def arm(d,action,slot,model=None):
    check(action in RESOURCES,'action')
    base=plan8.case(d,action,dict(rules=[]),slot)
    program=base['policy']['r6']
    rule=program['r7']
    rule['fork9']=dict(action=action,expected=d.get('opening'),cut=d['tail'])
    rule['generation']=digest(['R9',model]) if model else digest(['R9',d['row']['split']])
    program['reviewPolicy']=digest(rule)
    return base

def order(data):
    seen=Counter();data=list(data);out=[]
    while data:
        def rank(x):
            return (seen[x['row']['group']], x['tail']['signal']=='inspection',
                x['prefix']['state']!='rival', digest(['R9-1',x['row']['id']]))
        x=min(data,key=rank)
        data.remove(x);out.append(x);seen[x['row']['group']]+=1
    return out

def survey(mode):
    check(not Path('campaign.json').exists() and not Path('armed9.json').exists(),'live')
    pts=read('bound9.json')
    todo={s:order(p for p in pts if p['row']['split']==s) for s in ('train','validation')}
    if mode=='sample':data=todo['train'][:3]+todo['validation'][:1]
    elif mode=='all':data=todo['train']+todo['validation']
    else:raise ValueError(mode)
    cases=[arm(p,'continue','control') for p in data]
    offline(cases)
    ok=[];reasons=Counter()
    for c,d in zip(cases,data):
        info=read(ROOT/'preflight'/key(c)/'result.json')
        if not verified(c):
            reasons[info.get('reason','incomplete')]+=1
            print('REJECT',c['task'],info.get('folder'))
            continue
        ok.append(dict(d,opening=info['opening'],features=info['features']))
    print('READY',len(ok),'rejected',reasons,flush=True)
    if mode=='all':save('replayed9.json',ok)
if __name__ in ('__main__','__mp_main__'):stream81.install()
if __name__=='__main__':
    os.umask(0o077)
    survey(sys.argv[1])
