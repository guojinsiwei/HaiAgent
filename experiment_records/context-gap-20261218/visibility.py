"""Only use historical event metadata and receipts. Never replay an action."""
from audit import *
RAW=SRC.parent/'longcli-dh-raw-full20-20261004'/'received'
def events(f):
    by_id={}
    with f.open(encoding='utf-8') as src:
        for line in src:
            a=json.loads(line)
            if a['event']=='tool_start':by_id[a['call_id']]=a
            if a['event']=='tool_end':
                yield by_id.pop(a['call_id']),a['result'],a['after_revision']
    assert not by_id
def repeats(f):
    seen={};state=None
    for a,r,after in events(f):
        c=a['command']; args=c.get('argv')
        if not args or a['before_revision']!=state or after!=state:
            seen.clear()
        state=after
        if not args or not after or a['before_revision']!=after or r['timed_out'] or r['blocked'] or r['background_output_open']:
            continue
        key=(a['before_revision'],c.get('cwd'),tuple(args),c.get('stdin'),r['exit_code'],r['stdout_sha256'],r['stderr_sha256'])
        if key in seen:
            prev=seen[key]
            missing=bool(re.search(r'command not found\b|No such file or directory|No module named',r['stderr']))
            yield dict(task=f.parents[1].name[5:],previous=prev,current=a['call_id'],visible=int(prev in a['visible_tool_ids']),missing=int(missing),clipped=int(r['output_truncated']),revision=after[:16])
        seen[key]=a['call_id']
def build():
    files=sorted(RAW.glob('raw--*/trace/events.jsonl'))
    assert len(files)==20
    rows=[row for f in files for row in repeats(f)]
    save('raw_repeats.csv',rows)
    for name,gg in [('all',rows),('missing',[r for r in rows if r['missing']]),('complete and missing',[r for r in rows if r['missing'] and not r['clipped']])]:
        print(name,len(gg),sum(r['visible'] for r in gg),Counter(r['task'] for r in gg))
    f=RAW/'raw--cmu15_445_p2/trace/events.jsonl'
    bad=[];good=[];rr=[];obs=set();current=None
    for a,r,h in events(f):
        j=a['call_id']
        if j>=218:
            assert h and (current is None or h==current)
            if a['before_revision'] is None:assert j in (531,532)
            else:assert h==a['before_revision']
        if j==218:current=h
        if 'project-tutorial/*.md' in r['stderr'] and 'No such file' in r['stderr']:
            assert good
            ids=a['visible_tool_ids']
            rr.append(dict(call=j,turn=a['turn'],last_file_observation=good[-1],
                 visible_tools=' '.join(map(str,ids)),prior_related_in_context=' '.join(map(str,sorted(obs.intersection(ids)))),
                 prior_lookup_errors_in_context=' '.join(map(str,sorted(set(bad).intersection(ids)))),revision=h[:16]))
            bad.append(j)
        args=str(a['command'].get('argv'))
        if 'project2.md' in args or 'project2.md' in r['stdout']:obs.add(j)
        if 'project2.md' in args and r['stdout'].startswith('# Overview'):good.append(j)
    assert len(rr)==11 and all(not (u['prior_related_in_context'] or u['prior_lookup_errors_in_context']) for u in rr)
    save('raw_path.csv',rr)
if __name__=='__main__':build()
