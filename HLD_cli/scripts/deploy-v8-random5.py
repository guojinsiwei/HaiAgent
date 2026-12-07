"""Fresh random five-task V8 pilot, compared with frozen V7 history."""
from pathlib import Path
import base64,io,json,random,subprocess,zipfile

WORK=Path(__file__).resolve().parents[2]
OUT=WORK/'HLD_cli/verification/v8-random5-20261201';OUT.mkdir(exist_ok=True)
audit=json.loads((WORK/'reports/hld-recuris-interaction-audit-20261022/audit.json').read_text())
history=[r for r in audit['tb89_records'] if r['arm']=='hld']
names=sorted({r['task'] for r in history});assert len(names)==89
selected=random.Random(20261201).sample(names,5)
selection={'seed':20261201,'population':names,'selected':selected,'method':'random.Random(seed).sample(sorted(all89),5)','historical_v7':[r for r in history if r['task'] in selected]}
(OUT/'selection.json').write_text(json.dumps(selection,indent=2),encoding='utf-8')
remote=r'''
from pathlib import Path
import hashlib,json,shutil,subprocess,sys,tarfile,socket
home=Path('/mnt/sdb/home/lizh639');root=home/'tb2-hld-v8-random5-20261201';base=home/'tb2-hld-v8-v91-paired20-20261023'
assert socket.gethostname()=='BC-Server01'
selection=json.load(sys.stdin);names=selection['selected'];assert len(names)==5
root=root.with_name(root.name+'-r1')
root.mkdir()
def read(p):return json.loads(p.read_text())
def save(p,d):p.write_text(json.dumps(d,indent=2))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
for name in ['runtime-final.tar.gz','python-runtime.tar.gz','verifier-deps.tar.gz']:
 assert sha(base/name)==read(base/'ready.json')['files'][name]
 shutil.copy2(base/name,root/name)
for file in base.glob('*.py'):shutil.copy2(file,root/file.name)
(root/'venv').symlink_to((base/'venv').resolve(),target_is_directory=True)
sources={spec['name']:(folder,spec) for folder in [home/'tb2-hld-recuris50-20261020',home/'tb2-hld-recuris39-20261021'] for spec in read(folder/'tasks.json')['tasks']}
assert sorted(sources)==selection['population']
(root/'dependencies/official/tasks').mkdir(parents=True)
for name in names:
 folder,spec=sources[name];shutil.copytree(folder/'dependencies/official/tasks'/name,root/'dependencies/official/tasks'/name)
 cache=root/'dependency-cache'/name;cache.mkdir(parents=True)
 archive=folder/'dependency-cache'/name/'dependencies.tar';receipt=folder/'dependency-cache'/name/'ready.json'
 assert sha(archive)==read(receipt)['archive_sha256'];shutil.copy2(receipt,cache/'ready.json');shutil.copy2(archive,cache/'dependencies.tar')
shutil.copy2(base/'dependencies/network_proxy.py',root/'dependencies/network_proxy.py')
save(root/'dependencies/ready.json',{'files':{p.relative_to(root/'dependencies').as_posix():sha(p) for p in (root/'dependencies').rglob('*') if p.is_file()}})
save(root/'tasks.json',{'benchmark':'Terminal-Bench 2.0','commit':'69671fbaac6d67a7ef0dfec016cc38a64ef7a77c','population':89,'tasks':[sources[n][1] for n in names]})
save(root/'selection.json',selection);save(root/'history.json',{})
contract={'task_count':5,'trial_count':5,'concurrency':2,'solver_seconds':7200,'paid_attempts_per_arm_task':1,'per_run_cny':8,'campaign_cny':40}
save(root/'experiment.json',contract)
(root/'experiment.py').write_text("import json\nEXPECTED="+repr(contract)+"\ndef validate_protocol(root):\n c=json.loads((root/'experiment.json').read_text());p=json.loads((root/'protocol.json').read_text());assert c==EXPECTED and p['experiment']==c\n assert len(json.loads((root/'tasks.json').read_text())['tasks'])==5\n return c\n")
protocol=read(base/'protocol.json');protocol.update(arms=['HLD v8 frozen'],selection=names,paired_tasks=5,total_trials=5,max_trials_with_retry=5,concurrency={'total':2,'per_arm':2},experiment=contract,comparison='Fresh random five V8 trials versus historical V7 selected effective attempts; temporal comparison, not concurrent paired runs')
protocol['budget']['campaign_cny']=40;save(root/'protocol.json',protocol)
rows=[{'task':n,'arm':'hld-old','stage':'first','job':f'tb2v8r5-{i+1:02d}-hld-old-{n}','state':'pending'} for i,n in enumerate(names)]
save(root/'claimed-pending.json',{'rows':rows})
profile=read(base/'budget-profile.json');profile.update(campaign_limit_microcny=40000000,jobs=[r['job'] for r in rows]);save(root/'budget-profile.json',profile)
for filename,replacements in {
 'campaign.py': [('PORT=29731','PORT=39831'),('port=29732','port=39832'),('len(active)>=4','len(active)>=2'),('total_trials=40','total_trials=5'),('total_concurrency=4','total_concurrency=2')],
 'queue_policy.py':[("ARMS=('hld-old','hld-new')","ARMS=('hld-old',)"),('>=4','>=2')],
 'tb_capacity_policy.py':[('len(active)>=4','len(active)>=2')],
}.items():
 p=root/filename;body=p.read_text()
 for old,new in replacements:assert old in body,(filename,old);body=body.replace(old,new)
 p.write_text(body)
# Archive contains frozen V8 plus unused V9.1; arm is exclusively hld-old.
with tarfile.open(root/'runtime-final.tar.gz') as archive:
 lock=read(base/'algorithm-source-lock.json');algorithm=archive.extractfile('hld-old/src/full-integration.mjs').read()
 assert hashlib.sha256(algorithm).hexdigest()=='ad31fedfcf80853f113a8e5c9319aeed4069b33518b6b5d00c0a73418121b09d'
 config=archive.extractfile('kz/.runtime/hld-old.patch.yml').read().decode();assert '/opt/hld-old/src/plugin.mjs' in config and 'efficiencyEnabled: true' not in config
 assert 'maxRequests: 400' in config and 'maxTools: 600' in config
save(root/'algorithm-source-lock.json',{'version':'HLD v8 frozen','full-integration_sha256':hashlib.sha256(algorithm).hexdigest(),'runtime_sha256':sha(root/'runtime-final.tar.gz'),'arm':'hld-old','new_critic_enabled':False,'compact_role_changes_enabled':False})
for port in [39831,39832]:
 with socket.socket() as s:s.bind(('0.0.0.0',port))
files={p.name:sha(p) for p in root.iterdir() if p.is_file() and p.name not in ['ready.json','validation.json']}
save(root/'ready.json',{'passed':True,'files':files})
save(root/'validation.json',{'passed':True,'algorithm_identity':True,'random_selection_frozen':True,'paid_calls':0,'per_task_offline_preflight_required':True})
result=subprocess.run([str(root/'venv/bin/python'),str(root/'campaign.py')],cwd=root,capture_output=True,text=True)
assert result.returncode==0,result.stdout+result.stderr
print(json.dumps({'deployed':True,'root':str(root),'tasks':names,'algorithm':'HLD v8 frozen','calls':0}))
'''
def command(code):return "python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(code.encode()).decode()+"'))\""
ssh=['ssh','-T','-o','BatchMode=yes','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236']
r=subprocess.run(ssh+[command(remote)],input=json.dumps(selection),text=True,capture_output=True,timeout=240)
print(r.stdout);print(r.stderr[-2500:]);r.check_returncode()
