"""Feed withheld real training pairs through the R6 update path and verify withdrawal."""
from copy import deepcopy
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from protocol_r6 import after,by_action,fit,predict,read,check
rows=read('history-r6.json')['rows']
cells=[r for r in rows if r['domain']=='appworld' and r['context']['uncertainty']=='few'
       and r['state']=='solo' and set(by_action(r))=={'native','contrast'}]
check(len(cells)>=5,'need representative original forks')
def route(data):
    return predict(fit(data),'appworld','solo',cells[0]['context'])
base=deepcopy(cells)
feedback=[]
for x in base:
    choices=by_action(x)
    missing=deepcopy(choices['native'])
    x['parent']=choices['contrast']
    # This arm only marks an absent direct observation in the unit test.
    x['child']={'policy':{'solo':'deepen'}}
    feedback.append(dict(task=x['task'],group=x['group'],split='train',state=x['state'],
                         context=x['context'],target='contrast',origin=x['experiment'],
                         new=missing,status='matched',requested=0))
actual,extra=after(base,feedback)
check(not extra and route(base)=='native' and route(actual)=='contrast','real feedback disconnected')
print('ORIGINAL_PAIRS',len(actual),'native -> contrast')
# Negative control, not an experimental score.
bad=deepcopy(feedback)
k=next(i for i,x in enumerate(cells) if by_action(x)['contrast']['score']==0)
bad[k]['new']['score']=1
check(route(after(base,bad)[0])=='native','regression not withdrawn')
alternate=deepcopy(feedback)
alternate[k]['requested']=1
subset,extra=after(base,alternate)
check(len(extra)==1 and by_action(subset[k]).get('native') is None,'compound intervention credited')
check(after(base,[{'status':'error'}])[0]==base,'engineering error counted')
for name in ('group','origin','split','state'):
    bad=deepcopy(feedback);bad[0][name]='foreign'
    try:after(base,bad)
    except ValueError:pass
    else:raise AssertionError('contamination '+name)
print('NEGATIVE_CONTROLS_OK rollback, mixed action, outage, foreign feedback')
