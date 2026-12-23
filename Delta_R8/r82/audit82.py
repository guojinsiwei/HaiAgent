"""Read the frozen R8/R8.1 32 paired trials. No model calls or raw text exports.

Target mentions are descriptive diagnostics only. They never change historical
rewards, intervention labels, training data, or the causal attribution gate.
"""
import ctypes as ct
import ctypes.util
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path('/mnt/data3/surf3/delta-r81-complete-20261216')
PRIOR = ROOT.with_name('delta-r8-retry1-20261216')
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
from guard81 import follow_through, path
from trace8 import trace, valid, matches


def check(ok, label):
    if not ok:
        raise ValueError(label)


def read(f):
    return json.loads(f.read_bytes())


def lines(f):
    return [json.loads(line) for line in f.read_bytes().splitlines() if line]


def session(a):
    # DSH appends one zstd frame per update. A single-frame decode loses messages.
    f, = (a/'home'/'sessions').rglob('session.v4.jsonl.zstd')
    lib = ct.CDLL(ctypes.util.find_library('zstd'))
    lib.ZSTD_decompress.argtypes = ct.c_void_p, ct.c_size_t, ct.c_void_p, ct.c_size_t
    lib.ZSTD_decompress.restype = ct.c_size_t
    lib.ZSTD_isError.argtypes = ct.c_size_t,
    source = f.read_bytes()
    for mb in (8, 32, 128):
        buf = ct.create_string_buffer(mb << 20)
        n = lib.ZSTD_decompress(buf, len(buf), source, len(source))
        if not lib.ZSTD_isError(n):
            return [json.loads(line) for line in ct.string_at(buf, n).splitlines() if line]
    raise ValueError('session decode')


def verified(pair, col):
    r = pair[col]
    base = Path(r['origin']).resolve()
    check(base.is_relative_to(ROOT) or base.is_relative_to(PRIOR), 'unknown run')
    if 'source_attempt' in r:
        a = base/'audit'
        source = PRIOR/'runs'/r['job']/'child'
        check(r['added_requests'] == r['added_physical'] == 0 and
              hashlib.sha256((a/'official.json').read_bytes()).hexdigest() == r['official_sha256'],
              'mypy regrade')
        for item in ['provider-events.jsonl', 'host-ledger.jsonl', 'prefix-proof.json',
                     next((a/'kz').glob('*.jsonl')).relative_to(a)]:
            check((a/item).read_bytes() == (source/'audit'/item).read_bytes(), 'regrade trajectory drift')
    else:
        source = base/'child'
        a = source/'audit'
    job = read(source/'job.json')
    official = read(a/'official.json')
    tr = read(a/'pair-transport.json')
    proof = read(a/'prefix-proof.json')
    check(proof['verified'] and job['experiment'] == proof['experiment'] == r['experiment'] == tr['experiment']
          and official['id'] == tr['task'] == pair['task'] == job['task']
          and official['score'] == r['score'] and r['status'] == 'scored', 'identity/grade')
    e = lines(a/'provider-events.jsonl')
    paid = {x['lease']:x for x in e if x['event']=='settlement_accepted'}
    bill = {x['lease']:x['usage'] for x in lines(a/'host-ledger.jsonl') if x['event']=='settled'}
    check(tr['ok'] and not tr['unsettled'] and len(paid)==tr['requests']
          and set(paid)==set(tr['leases'])=={x['lease'] for x in e if x['event']=='request'}
          and bill=={k:v['usage'] for k,v in paid.items()}
          and sum(v['tokens'] for v in paid.values())==r['physical']==tr['tokens']
          and r['physical']+job['prefix_tokens']==r['tokens'], 'usage')
    journal, = (a/'kz').glob('*.jsonl')
    log = lines(journal)
    replay = trace(job['policy']['r6']['r7'], log)
    check(all(v == r[k] for k,v in replay.items()), 'trace audit')
    replay['followed'] = follow_through(log, replay)
    return log,a,dict(replay,action=r['action']),proof['state_sha256']


def target(trial, domain):
    """A conservative lexical target audit. No reward from mere target overlap."""
    if not trial:
        return 'none', ''
    key = trial['locator'].lower()
    if domain=='swegym':
        return ('source_path' if '/' in key else 'symbol'),key
    if key.endswith('.py'):
        text = trial['check'].lower()
        for pat,term in [('simple note','show_note'),('directory','show_directory'),
                         ('alarm','show_alarms'),('recommendation','show_recommendations'),
                         ('password|credential','show_account_passwords')]:
            if re.search(pat,text):
                return 'script_wrapper',term
        return 'script_wrapper',''
    return ('doc_path' if '/' in key else 'literal'),key


def tool_kind(e):
    if not e:return None
    if e['tool']!='bash':return e['tool']
    s = e['command']
    if 'client.py' in s:
        if '--read-only' not in s:return 'app_client'
        return 'readonly_inline' if '<<' in s else 'readonly_file' if '--file' in s else 'readonly_client'
    return 'bash'


def row_for(pair,col,data,trial,batch):
    log,a,b,opening = data
    def index(name):
        return next((i for i,e in enumerate(log) if e['event']==name),len(log))
    d = index('r7_delivered')
    request = index('r7_decision')
    all_obs = [(i,e['evidence']) for i,e in enumerate(log) if e['event']=='outcome' and
               (e.get('evidence') or {}).get('executed')]
    pos = d if b['delivered'] else request
    after = [(i,e) for i,e in all_obs if i>pos]
    next_plan = next((i for i,e in enumerate(log) if i>pos and e['event']=='semantic_planner_started'),len(log))
    same = [(i,e) for i,e in after if i<next_plan]
    scope = next((e['after'] for i,e in all_obs if e['id']==b.get('anchor')),None)
    def clean(e):
        return bool(valid(e) and not e.get('failureObserved') and e.get('exitCode') in (None,0))
    def compact(e):
        return e['id'] if e else None
    def first(seq):
        return next((e for i,e in seq),None)
    def yes(e):
        return bool(e and clean(e))
    def marked(e):
        return bool(needle and needle in e['command'].lower())
    kind,needle = target(trial,pair['domain'])
    hits = [(i,e) for i,e in all_obs if marked(e) and clean(e)]
    next_hit = next(((i,e) for i,e in hits if i>pos),(len(log),None))
    found = next_hit[1]
    head = first(after)
    proposal = trial if b['proposed'] else {}
    anchor = next((e for i,e in all_obs if e['id']==b.get('anchor')),None)
    obs = next((e for i,e in after if e['id']==b.get('observation')),None)
    msg,follow,step = False,False,None
    if b['delivered']:
        stream = session(a)
        ix, = [i for i,x in enumerate(stream) if x['type']=='user/message' and
               x['data'].get('id')==log[d]['messageId']]
        msg = any('Test this '+b['actual']+' prediction' in s.get('text','') for s in stream[ix]['data']['content'])
        follow = next((x['type'] for x in stream[ix+1:] if x['type'] in
                      ('request/header','tool/call','assistant/message','compaction')),None)=='request/header'
        step = next((x['data']['name'] for x in stream[ix+1:] if x['type']=='tool/call'),None)
    if not b['actual']:stage='not_triggered'
    elif b['actual']=='continue':stage='continue'
    elif b.get('abstained'):stage='abstained'
    elif not msg:stage='not_in_session'
    elif b['reviewed']:stage='reviewed'
    elif b['observed']:stage='observed'
    elif b.get('expired'):stage=b['expired']
    elif next_plan<len(log):stage='replanned_unclosed'
    else:stage='ended_unclosed'
    r=pair[col]
    return dict(split=pair['split'],batch=batch,domain=pair['domain'],task=pair['task'],arm=col,
        job=r['job'],score=r['score'],tokens=r['tokens'],physical=r['physical'],
        regraded='source_attempt' in r,assigned=r['action'],triggered=bool(b['actual']),actual=b['actual'],
        deferred=','.join(b['deferred']),stage=stage,anchor=b.get('anchor'),anchor_kind=tool_kind(anchor),
        progress=(b['features'] or {}).get('progress'),memory=(b['features'] or {}).get('memory'),
        rival=(b['features'] or {}).get('rival'),proposed=b['proposed'],cited=b['cited'],
        delivered=b['delivered'],in_session=msg,request_after_notice=follow,first_dsh_tool=step,
        proposed_tool=proposal.get('tool'),target_kind=kind,axis=b.get('axis'),
        first_action=compact(head),first_tool=tool_kind(head),first_clean=yes(head),
        replanned=next_plan<len(log),observed=b['observed'],observed_id=compact(obs),observed_clean=yes(obs),
        reviewed=b['reviewed'],verdict=b.get('outcome'),route=b.get('route'),followed=b['followed'],
        linked=path(b),expired=b.get('expired'),actions=len(all_obs),actions_before_replan=len(same),
        target_defined=bool(needle),target_seen_any=bool(hits),target_seen_before=any(i<pos for i,e in hits),
        target_seen_after=bool(found),target_after_id=compact(found),target_after_kind=tool_kind(found),
        target_before_replan=next_hit[0]<next_plan,target_first3=any(marked(e) and clean(e) for i,e in after[:3]),
        literal_first3=any(matches(e,trial['locator']) for i,e in after[:3]) if trial else False,
        tool_first3=any(e['tool']==trial['tool'] for i,e in after[:3]) if trial else False,
        same_scope_hit=bool(found and scope==found['before']==found['after']))


def main():
    rows=[]
    for n in range(1,5):
        batch=read(ROOT/(f'completed-train-{n}.json' if n<4 else 'guard-validation-pairs.json'))
        for pair in batch:
            col='candidate' if n<4 else 'fixed'
            left,right=verified(pair,'control'),verified(pair,col)
            check(left[-1]==right[-1],'unpaired openings')
            trial=next((e['trial'] for e in right[0] if e['event']=='r7_prediction'),None)
            x=row_for(pair,'control',left,trial,n if n<4 else 0)
            y=row_for(pair,col,right,trial,n if n<4 else 0)
            for r in (x,y):
                r['control_target_seen']=x['target_seen_any']
                r['same_decision_context']=bool(left[2].get('contextHash') and
                                               left[2].get('contextHash')==right[2].get('contextHash'))
                rows.append(r)
    check(len(rows)==len(set(r['job'] for r in rows))==64,'coverage')
    summary={}
    for arm in ('control','candidate','fixed'):
        for domain in ('appworld','swegym','all'):
            for split in ('train','validation'):
                group=[r for r in rows if r['split']==split and r['arm']==arm and domain in ('all',r['domain'])]
                if not group:continue
                summary['/'.join((split,arm,domain))]=dict(n=len(group),
                    stages=dict(Counter(r['stage'] for r in group)),linked=sum(bool(r['linked']) for r in group),
                    **{k:sum(r[k] for r in group) for k in ('score','tokens','physical','triggered','proposed',
                       'delivered','in_session','request_after_notice','observed','observed_clean','reviewed',
                       'followed','cited','target_defined','target_seen_any','target_seen_after',
                       'target_first3','control_target_seen','same_decision_context')})
    print(json.dumps(dict(rows=rows,summary=summary,notes=[
        'Target fields measure lexical overlap in non-failing commands only. They do not establish that a check was followed.',
        'Control target fields refer to the paired proposal. Without a decision, post-decision fields are inapplicable.',
        'Observed, reviewed and linked replay the frozen labels. Session presence does not establish model compliance.'])))


if __name__=='__main__':main()
