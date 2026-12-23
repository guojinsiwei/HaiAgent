"""Determine the transfer split by repository and seeded hash. Never read outcomes."""
from pathlib import Path
from collections import Counter
from hashlib import sha256
import os, json
HOME=Path(__file__).resolve().parent
PREVIOUS={'psf__requests-1142','psf__requests-2317','pydata__xarray-3305','pydata__xarray-3993','pydata__xarray-6744','pytest-dev__pytest-7571'}
def rank(task):return sha256(('20261220:'+task).encode()).hexdigest()
def save(name,obj):
    data=(json.dumps(obj,ensure_ascii=False,indent=2)+'\n').encode()
    (HOME/name).write_bytes(data)
    print(name,len(obj),sha256(data).hexdigest(),flush=True)
def split(rows):
    sizes=Counter(r['repo'] for r in rows)
    quotas={repo:1 for repo in sizes}
    quotas[sizes.most_common(1)[0][0]]+=6-len(sizes)
    sources=set()
    for repo,n in quotas.items():
        eligible=sorted((r['task'] for r in rows if r['repo']==repo),key=rank)
        sources.update(eligible[:n])
    assert len(rows)==len(set(r['task'] for r in rows))==len(set(r['image_id'] for r in rows))==36
    assert len(sources)==6
    results=[]
    for r in rows:
        raw=Path(r['path']).read_bytes()
        assert raw.strip() and sha256(raw).hexdigest()==r['instruction_sha256']
        t=r['task']
        role='source' if t in sources else 'target'
        results.append(dict(task=t,goal=raw.decode('utf-8'),image_id=r['image_id'],workdir=r['workdir'],
                            role=role,repo=r['repo'],commit=r['commit']))
    output=sorted(results,key=lambda x:(x['role'],rank(x['task'])))
    summary=dict(dataset='Harbor SWE-bench Verified 1.0',source='Local public instruction.md cache, registered tasks with a pinned local official image; no result files used.',
                 sampling='One source per repository plus one extra for the largest. Within each repository order by SHA256 of UTF-8 20261220:<task>. No historical outcomes used.',
                 catalog_sha256=sha256((HOME/'catalog.json').read_bytes()).hexdigest(),
                 previous_swe=sorted(PREVIOUS),by_role={})
    for role in ('source','target'):
        group=[r for r in output if r['role']==role]
        summary['by_role'][role]=dict(n=len(group),repositories=dict(Counter(r['repo'] for r in group)),
                  previous_overlap=sorted(PREVIOUS&{r['task'] for r in group}),
                  goal_over_8000_chars={r['task']:len(r['goal']) for r in group if len(r['goal'])>8000})
    assert not summary['by_role']['target']['previous_overlap']
    assert set(summary['by_role']['source']['repositories'])==set(summary['by_role']['target']['repositories'])
    print(json.dumps(summary['by_role']))
    save('selection.json',summary)
    save('tasks.json',output)
if __name__=='__main__':
    os.umask(0o077)
    split(json.loads((HOME/'catalog.json').read_bytes()))

