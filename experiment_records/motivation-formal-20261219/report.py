"""Offline integrity, progress, and masked export. Does not score semantics."""
from design import *
import argparse
def rejection(step):
    msg=step['output']
    if msg.startswith('Invalid query:'):
        if 'page_limit:' in msg:return 'page_size'
        if 'Unsupported API' in msg:return 'unsupported_endpoint'
        try:
            args=json.loads(step['action']).get('args')
            if isinstance(args,dict) and 'fields' in args:return 'nested_fields'
        except (AttributeError,ValueError):
            pass
        return 'api_arguments_or_format'
    if msg.startswith('Query rejected'):return 'api_rejected'
    if msg.startswith('Not found') or 'path not available' in msg:return 'unavailable_path'
    if not step['action']:return 'missing_action'
    return 'other_invalid'
def status():
    plan=verify()
    invalid={b:Counter() for b in BENCH}
    stats={b:dict(proposals=0,replays=0,finished=0,valid5=0,steps=0,valid_steps=0) for b in BENCH}
    physical=Counter();counts=Counter();pids=set();versions=Counter()
    rows=allocation()
    for row in rows:
        vid=row['blind_id'];root=R/'receipts'/vid
        if not root.exists():continue
        v=plan['tasks'][row['slot']];b=v['item']['benchmark'];c=stats[b]
        first=root/'first/accepted.json'
        if first.exists():c['proposals']+=1
        done=R/'results'/(vid+'.json')
        result=read(done) if done.exists() else {}
        if result:
            assert result['prefix']==v['paths'][row['state']] and result['id']==vid
            assert result['proposal']['physical_id']==read(first)['physical_id']
            assert result['branch']==(row['execute5']=='1')
            if result['branch']:
                c['finished']+=1
                assert result['steps'][0]['action']==result['proposal']['action']
                assert result['nvalid']==sum(x['valid'] for x in result['steps'])
                c['valid5']+=int(result['quota_met'])
        trials=sorted(root.glob('attempt-*'))
        counts['retries']+=max(0,len(trials)-1)
        any_replay=False
        for a in trials:
            if (a/'error.json').exists():counts['engineering_errors']+=1
            replay=a/'replayed.json'
            if replay.exists():
                assert read(replay)['hash']==v['paths'][row['state']]
                any_replay=True
            if result and a.name!=result['attempt']:continue
            if not result and a!=trials[-1]:continue
            for f in a.glob('step-*.json'):
                x=read(f);c['steps']+=1
                c['valid_steps']+=int(x['valid'])
                if not x['valid']:invalid[b][rejection(x)]+=1
                if x['output'].startswith('(no matches'):counts['empty_search']+=1
        if any_replay:c['replays']+=1
        if not result and len(trials)>=2 and all((a/'error.json').exists() for a in trials):
            counts['unresolved']+=1
        for folder in itertools.chain(root.glob('first/*/request.json'),root.glob('attempt-*/*/*/request.json')):
            req=read(folder)
            assert req['physical_id'] not in pids
            pids.add(req['physical_id'])
            assert req['prefix']==v['paths'][row['state']] and req['blind_id']==vid
            assert all(req[k]==plan['identity'][k] for k in ['weight_sha256','backend_fingerprint','provider','requested_model','loaded_model'])
            reply=folder.parent/'result.json'
            physical['sent']+=1
            if reply.exists():
                z=read(reply)
                assert z['physical_id']==req['physical_id']
                versions[str(z['returned_model'])]+=1
                physical['finished']+=1
                physical.update(z['response']['usage'])
                if z['response']['choices'][0]['finish_reason']=='length':physical['clipped']+=1
            elif (folder.parent/'error.json').exists():physical['failed']+=1
    totals={k:sum(z[k] for z in stats.values()) for k in stats['LongCLI']}
    doc=dict(experiment=EXP,observed=now(),lock=sha(PLAN),model=plan['identity'],returned_models=versions,
             benchmarks=stats,totals=totals,physical=physical,additional=counts,invalid_by_benchmark=invalid,targets={'proposals':2160,'branches':540})
    save(R/'progress.json',doc)
    print(json.dumps(doc,ensure_ascii=False))
    if totals['proposals']==2160 and totals['finished']==540:export()
    return doc
def export():
    plan=verify()
    cases={}
    lookup={}
    for row in allocation():
        v=plan['tasks'][row['slot']];i=v['item'];vid=row['blind_id']
        sample=read(R/'results'/(vid+'.json'))
        st=row['state']
        path=read(key(i))['paths'][st]
        assert digest(path)==sample['prefix']==v['paths'][st]
        # No experimental arm, card, outcome, job ids, source hashes, or future observations.
        context=dict(goal=i['goal'],tools=adapter(i).ACTION_HELP,
            history=[dict(action=x['action'],output=x['output']) for x in path])
        key0=digest(context)[:16]
        cases[key0]=context
        lookup[vid]=(key0,sample)
    for mode in ['proposal','execution']:
        masked=R/'blind'/mode
        masked.mkdir(parents=True,exist_ok=True)
        save(masked/'states.json',cases)
        with (masked/'items.jsonl').open('w') as f:
            for vid in sorted(lookup,key=lambda x:digest([mode,x])):
                ctx,sample=lookup[vid]
                if mode=='execution' and not sample['branch']:continue
                entry=dict(id=digest([mode,vid])[:18],context=ctx)
                if mode=='proposal':entry.update({k:sample['proposal'][k] for k in ['test','action']})
                else:entry.update(steps=[{k:t[k] for k in ('test','action','output')} for t in sample['steps']])
                f.write(json.dumps(entry,ensure_ascii=False)+'\n')
    print('Masked export ready for independent review.')
if __name__=='__main__':status()
