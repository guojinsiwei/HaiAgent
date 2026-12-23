"""Appended to collect.py by collect_retry.ps1. Only the retry is exported."""
task = 'pylint-dev__pylint-7080'
base = Path('.')
retry = Path('../swev-delta-r51-7080-20261215')
protocol = read(base/'protocol.json')
renewal = read(retry/'protocol.json')
assert renewal['experiment']=='edc554633d0e4a1bdddf8f36dbb28c7478f4fc7e5764d2323e9eaf0917f63e1a'
assert renewal['retry_of']==protocol['experiment']=='cf948b2cf2180056c1b6ab532b3fe42c6950f915ca3da5b2fb65e2e672ba2f10'
assert len(renewal['jobs'])==1 and renewal['jobs'][0] in protocol['jobs']
assert renewal['jobs'][0]['task']==task
except_keys={'jobs','experiment','retry_of','hashes'}
assert {k:v for k,v in protocol.items() if k not in except_keys}=={k:v for k,v in renewal.items() if k not in except_keys}
old_log = rows(base/'runs'/task/'delta'/'audit'/'gpt-settlement.jsonl')
old_failures = [{'request':i,'rejected':r['rejected'],'detail':r['tool_issue']}
                for i,r in enumerate(old_log,1) if r.get('rejected')]
assert [f['request'] for f in old_failures]==[30,31]
assert all(f['detail']['issues']==['terminal_index_mismatch'] for f in old_failures)
(fresh,) = read(retry/'summary.json')['rows']
assert fresh['experiment']==renewal['experiment'] and fresh['source']==protocol['arms']['delta']
assert fresh['phase']=='scored' and fresh['task']==task and fresh['score'] in (0,1)
settlements = rows(retry/'runs'/task/'delta'/'audit'/'gpt-settlement.jsonl')
assert len(settlements)==fresh['requests'] and all(not s.get('rejected') for s in settlements)
print(json.dumps(dict(experiment=renewal['experiment'],retry_of=renewal['retry_of'],task=task,
                      source=fresh['source'],initial_rejections=old_failures,
                      changed_files=sorted(k for k in set(protocol['hashes'])|set(renewal['hashes'])
                                           if protocol['hashes'].get(k)!=renewal['hashes'].get(k)),
                      row=extract(retry,fresh)),indent=2,sort_keys=True))
