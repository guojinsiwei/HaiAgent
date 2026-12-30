"""Resume a confirmed zero-output prefix failure. Preserve the full original ledger."""
from seed import *
import math,json
assert B.name=='eager-swe0-20261227'
fd=(B/'planning.lock').open('a')
fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
require(not (B/'started.json').exists() and not gate.held(),'already started')
plan=planload()
gate._plan=plan
require(all(sha((Path(__file__).parent/k).read_bytes())==v for k,v in read(D/'frozen.json')['files'].items()),'algorithm drift')
pt=next(p for p in plan['points'] if p['task']=='pytest-dev__pytest-7324')
key=pt['id'];d=D/key/'initial'
require(not (d/'tree.json').exists(),'already done')
events=[json.loads(l)for l in (d/'physical.jsonl').read_bytes().splitlines()]
errors=[x for x in events if x['event']=='error']
require(len(errors)==1 and errors[0]['uid']=='48cdb7d3999e48c6a4154ed18de295cf','wrong failure')
bad=errors[0];u=bad['usage']
require(bad['node']=='r1000' and bad['http']==200 and bad['error']=='usage' and
        bad['fingerprint']==client.FP and bad['posted'] and bad['top_k'] is None and
        u['completion_tokens']==0 and u['prompt_tokens']==u['total_tokens']==8568 and
        u['prompt_cache_hit_tokens']+u['prompt_cache_miss_tokens']==8568,'unexpected usage')
def charge_zero(row):
    x=row['usage']
    require(x['completion_tokens']==0 and x['prompt_tokens']>0 and x['prompt_tokens']==x['total_tokens']
         and x['prompt_cache_hit_tokens']+x['prompt_cache_miss_tokens']==x['prompt_tokens'],'bad counters')
    row.update(tokens=x['total_tokens'],unknown=False,charge=client.c.bill(client.c.RATES,
            dict(prompt=x['prompt_tokens'],completion=0,cache=x['prompt_cache_hit_tokens']),row['price_window']))
charge_zero(bad)
save(d/'settlement.json',dict(failed_uid=bad['uid'],tokens=bad['tokens'],charge=bad['charge'],
    original_reserve=bad['reserve'],at=now(),reason='HTTP 200 and 0 completion tokens, no recorded finish. Reissue this prefix only.'))
original=client.c.account
def account(row):
    if row['usage'].get('completion_tokens')==0:
        require(row['top_k'] is None and row['http']==200 and row['endpoint'].endswith('/beta/chat/completions'),'empty non-leaf')
        return charge_zero(row)
    return original(row)
client.c.account=account
client.install()
msg=read(B/'offline'/key/'input.json')
new=client.planner(d,plan,pt,msg,'initial')
done={r['node']:r for r in events if r['event']=='ok'}
def cached(name,prefix,limit,scan):
    if name in done:
        x=read(d/(name+'.json'))
        require(x['uid']==done[name]['uid'] and x['prefix']==prefix and
                sha(x['text'].encode())==done[name]['reply_sha'],'wrong prefix')
        return x['text'],x['distribution'],x['uid']
    require(name in ('r1000','r1001') and prefix and not scan and
            not (d/(name+'.json')).exists(),'not a pending leaf')
    if name=='r1000':require(sha(prefix.encode())==bad['prefix_sha'] and limit==bad['max_tokens'],'different prefix')
    return new(name,prefix,limit,scan)
tree=core.generate(cached,M)
require(len(tree['leaves'])==M,'changed leaf count')
save(d/'tree.json',tree)
log(D/'events.jsonl',dict(task=pt['task'],point=key,phase='initial',count=M,peak=tree['peak'],
    scanned=tree['measured'],at=now(),tree_sha=sha(serial(tree))))
counts={'swe':{p['id']:len(read(D/p['id']/'initial/tree.json')['leaves']) for p in plan['points']}}
save(D/'counts.json',counts)
counts['swe'].update(read(B.parent/'eager-swe1-20261227'/'planning/counts.json')['swe'])
require(len(counts['swe'])==10 and not core.allocate(counts['swe'],M),'unexpected allocation')
save(D/'allocation.json',dict(counts=counts,extra={}))
save(D/'complete.json',dict(at=now(),plan=plan['id'],status='ready'))
print('Recovered',len(done),'cached prefixes;',len(tree['leaves']),'leaves;',counts,flush=True)
