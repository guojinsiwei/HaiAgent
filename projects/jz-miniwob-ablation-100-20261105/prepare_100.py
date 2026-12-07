"""Prepare a paired 100-instance/four-arm experiment. No API or GUI calls."""
from pathlib import Path
import hashlib,json

ARMS=['full','without_local','without_task']
TEMPLATES={'form-sequence':'form','form-sequence-2':'form','form-sequence-3':'form','book-flight-nodelay':'form',
           'search-engine':'search','phone-book':'search','email-inbox-forward':'navigation',
           'email-inbox-reply':'navigation','email-inbox-star-reply':'navigation','navigate-tree':'navigation'}
TRAINING_SEEDS={20261105,20261106}
COMMIT='7fd85d71a4b60325c6585396ec4f48377d049838'

def build():
    tasks=[{'id':f'miniwob-{name}-{seed}','name':name,'seed':seed,'domain':domain,'split':'test'}
           for seed in range(31000,31010) for name,domain in TEMPLATES.items()]
    assert len(tasks)==100 and len({t['id'] for t in tasks})==100
    assert not any(t['seed'] in TRAINING_SEEDS for t in tasks)
    jobs=[]
    for i,t in enumerate(tasks):
        order=ARMS[i%len(ARMS):]+ARMS[:i%len(ARMS)]
        jobs.extend({'task_id':t['id'],'arm':a,'directory':t['id']+'/'+a} for a in order)
    assert len(jobs)==300 and all(sum(j['arm']==a for j in jobs)==100 for a in ARMS)
    return {'schema_version':1,'benchmark':'MiniWoB++ via BrowserGym','benchmark_commit':COMMIT,
            'deferred_arms':['without_collaboration'],'mode':'frozen_heldout','max_workers':4,'arms':ARMS,'tasks':tasks,'jobs':jobs,
            'budget_authorized':False,'budget_cny':None,
            'split_note':'New seeds within task families; this is not unseen-template generalization.',
            'required_preflight':['pinned runtime and task assets','all historical training task IDs excluded',
                'learned task experiences nonempty','collaboration comparison deferred until workflow differs',
                'equal model and per-task limits','one new shared experiment budget','fresh browser per episode']}

if __name__=='__main__':
    root=Path(__file__).resolve().parent
    data=build()
    authorization=root/'authorization.json'
    if authorization.exists():
        auth=json.loads(authorization.read_text(encoding='utf-8'))
        data.update(budget_authorized=auth.get('approved') is True,budget_cny=auth.get('budget_cny'))
    raw=(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode()
    (root/'manifest.json').write_bytes(raw)
    (root/'manifest.sha256').write_text(hashlib.sha256(raw).hexdigest()+'\n')
    print(json.dumps({'tasks':len(data['tasks']),'jobs':len(data['jobs']),'per_arm':100,'workers':4,'api_calls':0}))
