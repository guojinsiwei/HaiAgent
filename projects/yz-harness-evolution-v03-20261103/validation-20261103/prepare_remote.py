import json,pathlib,tarfile,subprocess
R=pathlib.Path(__file__).parent;root=R.parent
ids=['visualwebarena-reddit-132-14703c-52','webarena_verified-539-0259b9-72','webarena_verified-668-03e75c-70','androidworld-SportsTrackerT-342592-19']
fixtures=root.parent/'yz-harness-evolution-v02-20261103/real-test-20261103/fixtures'
rows=[]
for name in ids:
 m=json.loads((fixtures/name/'freeze.json').read_text());rows.append({k:v for k,v in m.items() if k not in ['files','sample_output','usage']})
(R/'selection.json').write_text(json.dumps(rows,indent=2))
with tarfile.open(R/'package.tar.gz','w:gz') as t:
 for p in (root/'yz_source').rglob('*'):
  if p.is_file() and not any(x in p.parts for x in ['__pycache__','.test-tmp']):t.add(p,arcname='candidate/yz_source/'+p.relative_to(root/'yz_source').as_posix())
 for name in ['capture.py','selection.json','PLAN.txt']:t.add(R/name,arcname=name)
print(json.dumps({'cases':len(rows),'archive_bytes':(R/'package.tar.gz').stat().st_size}))
