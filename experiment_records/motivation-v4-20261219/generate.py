"""Free text probe. Blind review file excludes temperature, seed and logits."""
from local_model import runtime, query, now, HERE, MODEL, hashfile, WEIGHT
import hashlib,json,random,sys
F=HERE/'states.json'
LOG=HERE/'free.jsonl'
BLIND=HERE/'blind.jsonl'
def jobs():
    rng=random.Random(12192026)
    for c in json.loads(F.read_bytes()):
        grid=[(seed,t) for seed in [521,1049,1471,2027] for t in [.3,1.0]]
        rng.shuffle(grid)
        prompt=f"Task: {c['goal']}\nCurrent observation: {c['changed']}\nPropose the single most useful next diagnostic action. One concrete sentence, maximum 18 words. No explanation."
        for seed,temp in grid:
            q=query(prompt,seed,temp,42)
            q['options'].update(num_gpu=0,num_thread=7)
            q['logprobs']=False
            del q['top_logprobs']
            key=hashlib.sha256(json.dumps(q,sort_keys=True).encode()).hexdigest()[:12]
            yield dict(id=key,experiment='v4-free-v1',task=c['task'],state='changed',role='proposal',input_sha=hashfile(F)),q
def blind():
    items=[]
    for l in LOG.read_text(encoding='utf-8').splitlines():
        z=json.loads(l)
        if 'error' not in z:
            items.append(dict(key=z['id'],task=z['task'],text=z['response']['response'],finish=z['response'].get('done_reason')))
    random.Random(4919).shuffle(items)
    BLIND.write_text(''.join(json.dumps(z)+'\n' for z in items),encoding='utf8')
def run():
    complete=set()
    if LOG.exists():
        for line in LOG.read_text(encoding='utf8').splitlines():
            a=json.loads(line)
            assert a['input_sha']==hashfile(F) and a['weight_sha256']==WEIGHT
            if 'response' in a and 'error' not in a:complete.add(a['id'])
    with runtime() as (call,meta):
        for fields,q in jobs():
            if fields['id'] in complete:continue
            e=dict(**fields,**meta,time=now(),request=q)
            try:
                a=call('generate',q);a.pop('context',None)
                e['response']=a
                assert a['model']==MODEL
            except Exception as exc:
                e['error']=str(exc)[:256]
                raise
            finally:
                e['finished']=now()
                with LOG.open('a',encoding='utf8') as f:print(json.dumps(e),file=f)
            print(fields['id'],a['eval_count'],round(a['total_duration']/1e9,1),flush=True)
    blind()
if __name__=='__main__':
    run()
    if '--balance' in sys.argv:
        import pilot
        pilot.run()

