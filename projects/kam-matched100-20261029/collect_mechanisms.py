from pathlib import Path
import collections,json,tarfile,time,subprocess
N=Path('/data/share/lizh639/kam-matched100-20261029');A=N.parent/('kam-mechanism-audit-'+time.strftime('%Y%m%d-%H%M%S'))
A.mkdir();summary=[]
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
for b in ['osworld','webarena_verified']:
    for d in sorted((N/'environments'/b/'runs/suz').glob('*')):
        dst=A/b/d.name;dst.mkdir(parents=True)
        for name in ['controller.json','agent.jsonl','result.json','execution.json','worker-status.json','observation-events.jsonl']:
            p=d/name
            if p.exists():(dst/name).write_bytes(p.read_bytes())
        events=[]
        p=dst/'agent.jsonl'
        if p.exists():
            for line in p.read_text().splitlines():
                try:events.append(json.loads(line))
                except ValueError:pass
        controller=read(dst/'controller.json')
        summary.append(dict(benchmark=b,task=d.name,result=read(dst/'result.json'),controller_keys=list(controller),events=dict(collections.Counter(e.get('event') for e in events)),bytes=sum(p.stat().st_size for p in dst.iterdir())))
(A/'summary.json').write_text(json.dumps(summary,indent=2))
(A/'status.json').write_text(json.dumps(read(N/'status.json'),indent=2))
with tarfile.open(str(A)+'.tar.gz','w:gz') as tar:tar.add(A,arcname=A.name)
print(json.dumps(dict(snapshot=str(A),archive=str(A)+'.tar.gz',tasks=len(summary),bytes=Path(str(A)+'.tar.gz').stat().st_size,example=summary[:1])))
# All-container references protect even stopped containers belonging to other users.
def docker(*args):return json.loads(subprocess.check_output(['docker',*args],text=True))
ids=subprocess.check_output(['docker','ps','-aq'],text=True).split()
containers=docker('inspect',*ids) if ids else []
images=docker('image','inspect',*subprocess.check_output(['docker','image','ls','-aq'],text=True).split())
inventory={'containers':[dict(id=c['Id'],name=c['Name'],image=c['Image'],state=c['State']['Status'],labels=c['Config'].get('Labels'),size=None) for c in containers], 'images':[dict(id=i['Id'],tags=i.get('RepoTags'),created=i['Created'],size=i['Size'],labels=i['Config'].get('Labels')) for i in images]}
(A/'docker-inventory.json').write_text(json.dumps(inventory,indent=2))
refs={c['image'] for c in inventory['containers']}
candidates=[i for i in inventory['images'] if i['id'] not in refs and any(t.startswith(('suz-','opencua-','kam-')) for t in i['tags'] or [])]
print(json.dumps(dict(docker_inventory=str(A/'docker-inventory.json'),unreferenced_project_images=candidates)))
