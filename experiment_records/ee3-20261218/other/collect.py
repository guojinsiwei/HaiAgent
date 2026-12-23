"""Run read-only extractor. Only redacted tool-level data leave the experiment host."""
from pathlib import Path
import collections,gzip,json,subprocess,re
H=Path(__file__).resolve().parent
snap=json.loads((H.parent.parent/'five25-wire6-20261218/snapshot.json').read_text(encoding='utf-8-sig'))['scored']
ids=[[r[k] for k in ['task','label','audit','score']] for r in snap]
script="FINAL="+repr(ids)+"\n"+(H/'extract.py').read_text(encoding='utf8')
ssh=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','-J','jumpServer','surf3-new','python3 -B -']
out=subprocess.run(ssh,input=script.encode(),stdout=subprocess.PIPE,check=True,timeout=360)
rows,meta,fail=json.loads(gzip.decompress(out.stdout))
print('counts',len(rows),collections.Counter((r['method'],r['model']) for r in rows))
if fail:
    print('errors',collections.Counter((e[-2],e[-1]) for e in fail))
    print(fail[:4]);raise RuntimeError('review extractor')
print('missing',sum((collections.Counter(r['omitted']) for r in meta),collections.Counter()))
assert len({(r['pair'],r['method']) for r in rows})==len(rows)
for key in set(r['pair'] for r in meta):
    assert len(set(r['image'] for r in meta if r['pair']==key))==1,key
    assert 'delta' in set(r['method'] for r in meta if r['pair']==key)
text=''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows)
assert not re.search(r'(?i)(Bearer\s+|sk-|gh[pousr]_)[A-Za-z0-9._\-]{10,}',text)
(H/'manifest.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf8')
(H/'traces.jsonl').write_text(text,encoding='utf8')
print('pairs',len(set(r['pair'] for r in rows)),'steps',sum(len(r['steps']) for r in rows))
