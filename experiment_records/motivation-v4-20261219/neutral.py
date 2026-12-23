"""Matched-token placebo. Never use model outputs to tune the note, only count input tokens."""
from local_model import runtime, now, HERE, MODEL
import hashlib,json
source=[json.loads(s) for s in (HERE/'choice.jsonl').read_text(encoding='utf8').splitlines()]
assert len(source)==216
LOG=HERE/'neutral.jsonl'
names={12:'',15:' in this workspace',16:' in the current workspace',18:' in the same local test workspace'}
cues={c['task']:c['prior'] for c in json.loads((HERE/'states.json').read_bytes())}
def run():
    assert not LOG.exists()
    with runtime() as (call,meta):
        for i,x in enumerate(source):
            if not x['hint']:continue
            target=x['response']['prompt_eval_count']
            assert not source[i-1]['hint'] and source[i-1]['menu']==x['menu']
            size=target-source[i-1]['response']['prompt_eval_count']+2
            note='This note was recorded during a previous run of the task'+names[size]+'.'
            q=dict(x['request'])
            assert q['prompt'].count(cues[x['task']])==1
            q['prompt']=q['prompt'].replace(cues[x['task']],note)
            key=hashlib.sha256(json.dumps(q,sort_keys=True).encode()).hexdigest()
            e={k:x[k] for k in ['task','state','order','menu','role','input_sha']}
            e.update(dict(id=key,experiment='v4-neutral-v1',hint='placebo',time=now(),request=q,**meta))
            try:
                a=call('generate',q);a.pop('context',None)
                e.update(response=a,delta_tokens=a['prompt_eval_count']-target)
                assert a['model']==MODEL and a.get('logprobs')
            except Exception as exc:
                e['error']=str(exc)[:256]
                raise
            finally:
                e['finished']=now()
                with LOG.open('a',encoding='utf8') as f:print(json.dumps(e),file=f)
            if e['delta_tokens']:print(i,size,e['delta_tokens'],flush=True)
if __name__=='__main__':run()
