from infra_tb import ROOT,read,sha
from fork_gate import require
def build(pts):
    scenes={p['task'].split('_')[0] for p in pts}
    mem={};evidence={}
    for p in pts:
        t=p['task']
        old=t
        if t in NEW:
            row=NEW[t]
            goal=p['instruction'].split('\n\nSimulated AppWorld time ')[0].strip()
            require(sha(goal.encode())==row['goal'] and row['source']==min(row['scores'],key=lambda x:(-row['scores'][x],x)),'retrieval drift')
            old={'0de03ea_1':'31dc501_2','f323bae_2':'b6d1104_1'}[row['source']]
        folder=('tb-fork-relay-20261224' if old=='raman-fitting' else
            'mixed-fork-relay-75-20261224' if old in ['log-summary-date-ranges','31dc501_2'] or t in NEW else 'hard-fork-relay-20261224')
        f=ROOT/folder/'memory'/(old+'.json')
        m=read(f)
        require(m['task']==old and m['source'].split('_')[0] not in scenes and m.get('benchmark',p['benchmark'])==p['benchmark']
            and sha(m['memory'].encode())==m['sha'] and all(q['task'] not in m['memory'] for q in pts),'memory contamination '+t)
        if t in NEW:require(m['source']==row['source'],'wrong source')
        mem[t]=dict(task=t,memory=m['memory'],source=m['source'],sha=m['sha'])
        evidence[t]=dict(source=m['source'],sha=m['sha'],archive=str(f),archive_sha=sha(f.read_bytes()),
            retrieval=NEW.get(t),cosine=NEW[t]['scores'][m['source']] if t in NEW else m['cosine'])
    return mem,evidence
