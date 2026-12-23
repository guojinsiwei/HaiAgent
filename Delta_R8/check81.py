"""Staged, non-paid test. Uses no validation trajectory or score."""
from run81 import *
from cycle8 import join
from run61 import verified
import guard81

def check_all():
    intact()
    plan=read('plan-g2.json')
    for learn in (False,True):
        history=[]
        model=plan8.INIT
        for i in range(3):
            examples=join(plan8.training(plan,i,model))
            for pair in examples:
                for k in ('control','candidate'):
                    a=pair[k]
                    treatment=a['action']=='contrast'
                    a.update(status='scored',actual=a['action'],cited=treatment,delivered=treatment,
                        features=dict(memory='applicable',rival='ready',progress='blocked'),
                        score=1,tokens=80 if treatment else 100,observed=learn and treatment)
            model=refit(history,model,examples)
            history.extend(examples)
        jobs,refs=schedule(plan,model,plan8.INIT)
        assert len(jobs)==(8 if learn else 0)
        assert len(model['rules'])==(2 if learn else 0)
        assert len(schedule(plan,model,model)[1])==8
        assert model['forecast']['counts']['pairs']==8
        print('synthetic cycle',len(history),len(model['rules']),len(jobs),len(refs))
    # Use only train environments to exercise the learned-mode loader.
    samples=[plan8.case(plan['descriptors'][x['task']],'learned',model,'learned') for x in plan['waves'][0][:2]]
    assert len(offline(samples))==2
    assert all(verified(c) for c in samples)
    assert not (ROOT/'campaign.json').exists()
    print('passed without paid requests',flush=True)

if __name__=='__main__':
    os.umask(0o077)
    check_all()
