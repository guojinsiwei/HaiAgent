from pathlib import Path
import hashlib,json,tarfile
P=Path(__file__).resolve().parent;S=P.parent/'KaM-engineering-repair-20261029';OLD=P.parent/'KaM-agent-eval-critic-20261029'
names=['python/runtime.py','python/curl_transport.py','python/agent_eval_critic.py','src/rpc.mjs',
       'tests/test_engineering_repair.py','tests/test_stream_transport.py']
manifest={n:{'before':hashlib.sha256((OLD/n).read_bytes()).hexdigest() if (OLD/n).exists() else None,
             'after':hashlib.sha256((S/n).read_bytes()).hexdigest()} for n in names}
(P/'patch-manifest.json').write_text(json.dumps(manifest,indent=2))
with tarfile.open(P/'repair-patch.tar.gz','w:gz') as t:
    for n in names:t.add(S/n,arcname=n)
    t.add(P/'patch-manifest.json',arcname='patch-manifest.json')
print(json.dumps({'files':len(names),'bytes':(P/'repair-patch.tar.gz').stat().st_size}))
