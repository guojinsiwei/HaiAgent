"""Post-hoc wording robustness check. Same goal, observations and choices, alternate description of prior practice."""
from local_model import runtime, now, HERE, MODEL
import hashlib,json
source=[json.loads(s) for s in (HERE/'choice.jsonl').read_text(encoding='utf8').splitlines()]
assert len(source)==216
LOG=HERE/'paraphrase.jsonl'
names={
    'longcli:61810_traps':'A similar compilation error cleared once the application could see the operating system interface.',
    'tb21:chess-best-move':'In earlier puzzles, trying every possible defense exposed missed mates in the position we had recorded.',
    'sweverified:pydata__xarray-7229':'Last time, a tiny fixture with contrasting measurement names exposed leakage from values onto axes.',
    'tb2:log-summary-date-ranges':'We previously checked the report against the number of records containing a given word anywhere.',
    'tb21:query-optimize':'Previously, matching the complete result sets of the slow and fast versions established agreement.',
    'swepro:openlibrary-08ac40d':'The project previously relied on a narrow regression suite for extracting personal names from records.'
}
cues={c['task']:c['prior'] for c in json.loads((HERE/'states.json').read_bytes())}
def run():
    assert not LOG.exists()
    with runtime() as (call,meta):
        for i,x in enumerate(source):
            if not x['hint']:continue
            target=x['response']['prompt_eval_count']
            q=dict(x['request'])
            assert q['prompt'].count(cues[x['task']])==1
            q['prompt']=q['prompt'].replace(cues[x['task']],names[x['task']])
            key=hashlib.sha256(json.dumps(q,sort_keys=True).encode()).hexdigest()
            e={k:x[k] for k in ['task','state','order','menu','role','input_sha']}
            e.update(dict(id=key,experiment='v4-paraphrase-v1',hint='paraphrase',time=now(),request=q,**meta))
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
if __name__=='__main__':run()
