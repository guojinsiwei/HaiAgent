"""One fresh, budget-isolated pair per eligible R3p outage. Preserve all original receipts."""
from transfer import *
from collections import Counter
SRC=ROOT.parent/'delta-r52-train-20261215-r3p'
SOURCE_CAMPAIGN='bae1f1cc25b737ea7dc3e64a33baeac842eda10806461ff62f2b9d197edb00e0'
HYDRA={'swegym:facebookresearch__hydra-1601','swegym:facebookresearch__hydra-2332'}
PREFIX={'swegym:pydantic__pydantic-8500','swegym:conan-io__conan-12762'}
TRANSIENT={'gpt_stream_transport_error','gpt_stream_missing_final_receipt','gpt_invalid_sse_json','gpt_corrupt_stream_metered'}
PANDAS='swegym:pandas-dev__pandas-51206'
def reason(path,o):
    if o['status']!='error':return None
    a='child' if (path/'child/job.json').exists() else 'parent'
    arm=path/a
    p=arm/'audit'
    g=arm/'scratch/grader.json'
    if g.exists() and o['task'] in HYDRA and read(g).get('issues')==['pytest_snail_teardown']:
        return 'pytest_snail_teardown'
    f=p/'prefix-error.json'
    if f.exists() and o['task'] in PREFIX and read(f).get('reason')=='prefix_state_mismatch' and not (p/'prefix-proof.json').exists():
        return 'prefix_state_mismatch'
    f=p/'provider-events.jsonl'
    if not f.is_file():return
    v=lines(f)
    if not v:return
    responses=[x for x in v if x['event']=='response']
    if not responses:return
    last=responses[-1];code=last.get('code')
    if code=='gpt_policy_refusal' or any(x.get('error_code') in ('cyber_policy','content_filter') for x in responses):return
    if v[-1]['event'] not in ('reconciliation_required','settlement_accepted') or v[-1].get('lease')!=last.get('lease'):return
    if code in TRANSIENT:return code
    if code=='gpt_failed_missing_usage' and last.get('error_code') in ('server_error','upstream_timeout','internal_server_error','service_unavailable','overloaded'):return code

def audit():
    src=read(SRC/'campaign.json')
    entry=read('handoff.json')
    check(digest(src)==entry['source']==SOURCE_CAMPAIGN and src['worker']==WORKER and src['source']==SOURCE
          and src['peer']==gate.PEER and src['model']==gate.MODEL,'campaign')
    check(read(SRC/'progress.json')['status']=='held','old submission active')
    for name,h in src['hashes'].items():
        check(hashlib.sha256((SRC/name).read_bytes()).hexdigest()==h,'old drift '+name)
        if name not in ('prefix.mjs','scout.mjs','prefix.test.mjs','grade_extra.py'):
            check(hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==h,'base drift '+name)
    planned={r['id']:r for r in t.available(t.pool())}
    hist=[];tickets={}
    for domain in t.DOMAINS:
        seed=read(SRC/(domain+'-seed.json'))
        check(seed['source']==TAG and seed['digest']==digest(seed['history']),'invalid seed')
        hist.extend(seed['history'])
    base=R3/'recovery'/digest(PANDAS)[:16]
    ticket=read(base/'ticket.json')
    path=SRC/'continuing'/base.name
    check(read(path/'ticket.json')==ticket and read(path/'outcome.json') in hist and
          ticket['row']==planned[PANDAS] and digest(ticket)==read(path/'outcome.json')['experiment'],'pandas provenance')
    tickets[PANDAS]=(ticket,path)
    batches=sorted(SRC.glob('runs/*/batch.json'))
    check(len(batches)==entry['issued'],'old work changed')
    for i,f in enumerate(batches):
        b=read(f);r,=b['rows'];task=r['id']
        check(b['index']==i and b['experiment']==SOURCE_CAMPAIGN and b['phase']==r['split']=='train'
              and r==planned[task],'task drift '+task)
        directory=f.parent/digest(task)[:16]
        hist.append(dict(task=task,domain=r['benchmark'],split='train',status='previous'))
        tickets[task]=(dict(task=task,row=r,arms=b['arms'][r['benchmark']],origin=digest(b)),directory)
    check(len(hist)==len({x['task'] for x in hist})==42+entry['issued'] and all(x['split']=='train' for x in hist),'history')
    return hist,tickets

def previous(ticket,path):
    o=read(path/'outcome.json')
    b=ticket['row']
    exp=ticket.get('origin',digest(ticket))
    check(o['experiment']==exp and o['task']==b['id'] and o['domain']==b['benchmark'] and o['split']=='train','old identity')
    if o['status']=='matched':
        for a in ['parent','child']:
            job=read(path/a/'job.json')
            check(job['experiment']==exp and job['policy']==ticket['arms'][a] and read(path/a/'result.json')==o[a] and
                  read(path/a/'audit/official.json')==dict(id=b['id'],score=o[a]['score']),'pair drift')
        check(o['parent']['environment']==o['child']['environment'] and read(path/'child/audit/prefix-proof.json')['verified'],'proof')
    return o

def plan(tickets):
    repairs={}
    for task,(ticket,d) in tickets.items():
        if not (d/'outcome.json').exists():continue
        o=previous(ticket,d)
        issue=reason(d,o)
        if not issue:continue
        repairs[task]=dict(task=task,source=SOURCE_CAMPAIGN,issue=issue,origin=o['experiment'],outcome=digest(o),
                         row=ticket['row'],arms=ticket['arms'],original=str(d.relative_to(SRC)))
    return dict(sorted(repairs.items(),key=lambda e:(e[0] not in (HYDRA|PREFIX),e[0])))

def folder(task):return ROOT/'repairs'/digest(task)[:16]
def fresh(info):
    task=info['task'];path=folder(task)
    path.mkdir(exist_ok=True,parents=True)
    t.locked(path/'ticket.json',info)
    if not (path/'outcome.json').exists():
        check(not (path/'parent').exists() and not (path/'child').exists(),'partial job cannot be replayed')
    print('REPAIR',task,info['issue'],flush=True)
    return attempt(info['row'],digest(info),**info['arms'],root=path)
def assemble(domain,hist,tickets,repairs):
    data=[]
    for x in hist:
        if x['domain']!=domain:continue
        task=x['task']
        if task in tickets:
            ticket,d=tickets[task]
            if not (d/'outcome.json').exists():return
            x=previous(ticket,d)
            if reason(d,x) and task not in repairs:return
            if task in repairs:
                path=folder(task)
                if not (path/'outcome.json').exists():return
                x=read(path/'outcome.json')
                check(read(path/'ticket.json')==repairs[task] and x['experiment']==digest(repairs[task]) and
                      x['task']==task and x['domain']==domain and x['split']=='train','wrong replacement')
        data.append(x)
    pol,decisions=learn(read('handoff.json')['policy'][domain],data)
    return dict(history=data,policy=pol,decisions=decisions,source=SOURCE_CAMPAIGN,digest=digest(data))
if __name__=='__main__':
    hist,tickets=audit()
    jobs=plan(tickets)
    print('VALIDATED',len(hist),pending(tickets),Counter(x['issue'] for x in jobs.values()))
    print(list(jobs))
