NEW={'042a9fc_3': {'encoder': 'sentence-transformers/all-MiniLM-L6-v2', 'goal': '3591707be8a785bd64596cad31bd677c21ba26fea6f29664e0f1bf3d8d7c4762', 'revision': '1110a243fdf4706b3f48f1d95db1a4f5529b4d41', 'scores': {'0de03ea_1': 0.3989059144770501, 'f323bae_2': 0.09292288225673966}, 'source': '0de03ea_1', 'weights': '6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452'}, 'd18139b_2': {'encoder': 'sentence-transformers/all-MiniLM-L6-v2', 'goal': 'fde8cd19bbd3f3c24846327f14a40884f79c3c5a50d9fb9f60d2d42188e4819d', 'revision': '1110a243fdf4706b3f48f1d95db1a4f5529b4d41', 'scores': {'0de03ea_1': 0.05546634411046433, 'f323bae_2': 0.18658333050737047}, 'source': 'f323bae_2', 'weights': '6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452'}, 'ff58e36_2': {'encoder': 'sentence-transformers/all-MiniLM-L6-v2', 'goal': '5167d95ed9ef29df9f9f45da105eaeea7a4034ddf01a995025f6e32c73767db6', 'revision': '1110a243fdf4706b3f48f1d95db1a4f5529b4d41', 'scores': {'0de03ea_1': 0.07511152536521115, 'f323bae_2': 0.07836567411145354}, 'source': 'f323bae_2', 'weights': '6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452'}}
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
