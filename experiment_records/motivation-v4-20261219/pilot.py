"""Offline, fixed-menu diagnostic. One logit vector per prompt; no generated action is executed."""
from local_model import runtime, query, now, HERE, MODEL, hashfile, WEIGHT
import hashlib, json, sys
F=HERE/'states.json'
LOG=HERE/'choice.jsonl'
version='v4-probe-v1'
def prompts():
    for order in range(6):
        for j,c in enumerate(json.loads(F.read_bytes())):
            # Rotate across tasks, counterbalance response position by reversing the same menu.
            p=[0,4,2,1,5,3]
            p=p[j:]+p[:j]
            if order%2:p.reverse()
            off=2*(order//2)
            p=p[off:]+p[:off]
            opts='\n'.join(chr(65+i)+'. '+c['actions'][a] for i,a in enumerate(p))
            for phase in ('early','stable','changed'):
                for hint in [False,True]:
                    note=c['prior'] if hint else 'None.'
                    prompt=f"Choose the best next step for the current problem. Reply only with one letter A to F.\nTask: {c['goal']}\n{opts}\nCurrent observation: {c[phase]}\nPrior note: {note}\nAnswer:"
                    q=query(prompt,20261219)
                    q['options'].update(num_gpu=0,num_thread=7)
                    key=hashlib.sha256(json.dumps(q,sort_keys=True).encode()).hexdigest()
                    yield dict(id=key,experiment=version,task=c['task'],state=phase,order=order,hint=hint,menu=p,role='proposal',input_sha=hashfile(F)),q

def run(orders=6):
    complete=set()
    if LOG.exists():
        for line in LOG.read_text(encoding='utf8').splitlines():
            a=json.loads(line)
            assert a['input_sha']==hashfile(F) and a['weight_sha256']==WEIGHT
            if 'response' in a:complete.add(a['id'])
    with runtime() as (call,meta):
        for fields,q in prompts():
            if fields['id'] in complete or fields['order']>=orders:continue
            e=dict(**fields,**meta,time=now(),request=q)
            try:
                a=call('generate',q);a.pop('context',None)
                e['response']=a
                assert a['model']==MODEL and a.get('logprobs')
            except Exception as exc:
                e['error']=str(exc)[:256]
                raise
            finally:
                e['finished']=now()
                with LOG.open('a',encoding='utf8') as f:print(json.dumps(e),file=f)
            lp={x['token']:x['logprob'] for x in a['logprobs'][0]['top_logprobs']}
            print(e['order'],e['task'],e['state'],e['hint'],round(a['total_duration']/1e9,1),len(set('ABCDEF')&set(lp)),flush=True)
if __name__=='__main__':run(int(sys.argv[1]) if len(sys.argv)>1 else 6)
