
from pathlib import Path
import hashlib,json,shutil,subprocess,sys,tarfile,socket
home=Path('/mnt/sdb/home/lizh639');root=home/'tb2-hld-v7-repair2-paired5-20261202';base=home/'tb2-hld-v8-v91-paired20-20261023'
assert socket.gethostname()=='BC-Server01'
selection=json.load(sys.stdin);source_payload=selection.pop('source_payload');script_payload=selection.pop('script_payload');gate_receipts=selection.pop('gate_receipts');names=selection['selected'];assert len(names)==5;assert all(gate_receipts[n]['passed'] for n in ['offline-gate.json','paid-gate.json']);assert gate_receipts['paid-gate.json']['unknownRequests']==0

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
contract={'task_count':5,'trial_count':10,'concurrency':2,'solver_seconds':7200,'paid_attempts_per_arm_task':1,'per_run_cny':20,'campaign_cny':200}
save(root/'experiment.json',contract)
(root/'experiment.py').write_text("import json\nEXPECTED="+repr(contract)+"\ndef validate_protocol(root):\n c=json.loads((root/'experiment.json').read_text());p=json.loads((root/'protocol.json').read_text());assert c==EXPECTED and p['experiment']==c\n assert len(json.loads((root/'tasks.json').read_text())['tasks'])==5\n return c\n")
protocol=read(base/'protocol.json');protocol.update(arms=['HLD V7 frozen','HLD V7 repair2'],selection=names,paired_tasks=5,total_trials=10,max_trials_with_retry=10,concurrency={'total':2,'per_arm':1},experiment=contract,comparison='Fresh paired V7 vs repaired V7 CLI candidate; same tasks, model, resources, limits and verifier; historical results retained separately')
protocol['budget'].update(campaign_cny=200,per_run_cny=20,server_solver_seconds=7200,shared_requests=400,shared_tools=600)
protocol.update(source_by_arm={'hld-old':'bundle/hld-old (frozen HLD V7)','hld-new':'bundle/kz (HLD V7 repair2)'},historical_exposure=selection['historical_exposure'])
save(root/'protocol.json',protocol)
rows=[{'task':n,'arm':a,'stage':'first','job':f'tb2v7r2-{i+1:02d}-{a}-{n}','state':'pending'} for i,n in enumerate(names) for a in (['hld-old','hld-new'] if i%2==0 else ['hld-new','hld-old'])]
save(root/'claimed-pending.json',{'rows':rows})
profile=read(base/'budget-profile.json');profile.update(campaign_limit_microcny=200000000,task_limit_microcny=20000000,jobs=[r['job'] for r in rows]);save(root/'budget-profile.json',profile)
for filename,replacements in {
 'campaign.py': [('PORT=29731','PORT=40231'),('port=29732','port=40232'),('len(active)>=4','len(active)>=2'),('total_trials=40','total_trials=10'),('total_concurrency=4','total_concurrency=2')],
 'queue_policy.py':[('>=4','>=2'),("busy[r['arm']]<2","busy[r['arm']]<1")],
 'tb_capacity_policy.py':[('len(active)>=4','len(active)>=2')],
}.items():
 p=root/filename;body=p.read_text()
 for old,new in replacements:assert old in body,(filename,old);body=body.replace(old,new)
 p.write_text(body)

import base64,io,os,copy
source_bytes={arm:{name:base64.b64decode(data) for name,data in files.items()} for arm,files in source_payload.items()}
assert set(script_payload)=={'kz/scripts/restore-checkpoint.mjs'}
script_bytes={name:base64.b64decode(data) for name,data in script_payload.items()}
script_hashes={Path(name).name:hashlib.sha256(data).hexdigest() for name,data in script_bytes.items()}
v7hash='254de040efb63c4ed941b592808d4ad60ffc282ac20fb9ad072e2b2c5df3b448'
assert hashlib.sha256(source_bytes['hld-old']['full-integration.mjs']).hexdigest()==v7hash
candidate_hashes={name:hashlib.sha256(data).hexdigest() for name,data in source_bytes['kz'].items()}
assert all(gate_receipts[n]['sourceHashes']==candidate_hashes for n in ['offline-gate.json','paid-gate.json'])
assert all(gate_receipts[n]['scriptHashes']==script_hashes for n in ['offline-gate.json','paid-gate.json'])
save(root/'acceptance-gates.json',gate_receipts)
with tarfile.open(base/'runtime-final.tar.gz') as archive:
 baseline_helper='hld-old/scripts/restore-checkpoint.mjs'
 baseline_helper_bytes=archive.extractfile(baseline_helper).read() if baseline_helper in archive.getnames() else None
 oldconfig=archive.extractfile('kz/.runtime/hld-old.patch.yml').read().decode()
 assert 'limitCny: 8' in oldconfig
 oldconfig=oldconfig.replace('limitCny: 8','limitCny: 20')
 candidateconfig=oldconfig.replace('/opt/hld-old/src/plugin.mjs','/opt/kz/src/cli-plugin.mjs')
 entry=archive.extractfile('kz/container-run.mjs').read().decode()
 # Pin flags independently for both arms; no inherited process flag can alter control.
 needle="const args=['--use-env-proxy'"
 identity="""env.HLD_CLI_CRITIC=bundle.arm==='hld-new'?'1':'0';
env.HLD_COMPACT_ROLES=bundle.arm==='hld-new'?'1':'0';
const sourceRoot=bundle.arm==='hld-old'?'/opt/hld-old':'/opt/kz';
const {createHash}=await import('node:crypto');
fs.writeFileSync(logs+'/algorithm-identity.json',JSON.stringify({arm:bundle.arm,source_sha256:createHash('sha256').update(fs.readFileSync(sourceRoot+'/src/full-integration.mjs')).digest('hex'),cli_critic:env.HLD_CLI_CRITIC==='1',compact_roles:env.HLD_COMPACT_ROLES==='1',request_limit:400,tool_limit:600,solver_seconds:7200,per_task_cny:20}));
"""
 assert needle in entry;entry=entry.replace(needle,identity+needle)
 shared_before=archive.extractfile('kz/shared-budget.mjs').read()
 shared_text=shared_before.decode()
 old_ready="record('budget_ready',{requests:400,tools:600,seconds:3000,estimatePeakCny:8});"
 new_ready="record('budget_ready',{requests:400,tools:600,seconds:7200,estimatePeakCny:20});"
 assert shared_text.count(old_ready)==1
 shared_text=shared_text.replace(old_ready,new_ready)
 assert shared_text.replace(new_ready,old_ready)==shared_before.decode()
 replacements={'kz/container-run.mjs':entry.encode(),'kz/.runtime/hld-old.patch.yml':oldconfig.encode(),'kz/.runtime/kz.patch.yml':candidateconfig.encode(),'kz/shared-budget.mjs':shared_text.encode()}
 replacements.update(script_bytes)
 # The original common context overlay is identical for the two arms.
 context=archive.extractfile('kz/.runtime/hld-new-context.patch.yml').read().decode()
 assert 'efficiency' not in context.lower()
 with tarfile.open(root/'runtime-building.tar.gz','w:gz') as target:
  written=set()
  for member in archive:
   if any(member.name==arm+'/src' or member.name.startswith(arm+'/src/') for arm in source_bytes):continue
   if member.name in replacements:
    data=replacements[member.name];info=copy.copy(member);info.size=len(data);target.addfile(info,io.BytesIO(data));written.add(member.name)
   else:target.addfile(member,archive.extractfile(member) if member.isfile() else None)
  for name,data in replacements.items():
   if name not in written:
    info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o644;target.addfile(info,io.BytesIO(data))
  for arm,files in source_bytes.items():
   for name,data in files.items():
    info=tarfile.TarInfo(arm+'/src/'+name);info.size=len(data);info.mode=0o644;target.addfile(info,io.BytesIO(data))
 (root/'runtime-building.tar.gz').replace(root/'runtime-final.tar.gz')
with tarfile.open(root/'runtime-final.tar.gz') as archive:
 for arm,files in source_bytes.items():
  for name,data in files.items():assert archive.extractfile(arm+'/src/'+name).read()==data
 for config in ['kz/.runtime/hld-old.patch.yml','kz/.runtime/kz.patch.yml']:
  text=archive.extractfile(config).read().decode()
  assert all(x in text for x in ['maxRequests: 400','maxTools: 600','wallSeconds: 7200','limitCny: 20','semanticPlannerEnabled: true'])
 assert '/opt/kz/src/cli-plugin.mjs' in archive.extractfile('kz/.runtime/kz.patch.yml').read().decode()
 assert archive.extractfile('kz/shared-budget.mjs').read()==shared_text.encode()
 for name,data in script_bytes.items():assert archive.extractfile(name).read()==data
 assert (archive.extractfile(baseline_helper).read() if baseline_helper in archive.getnames() else None)==baseline_helper_bytes
save(root/'common-budget-telemetry-repair.json',{'before_sha256':hashlib.sha256(shared_before).hexdigest(),'after_sha256':hashlib.sha256(shared_text.encode()).hexdigest(),'old_line':old_ready,'new_line':new_ready,'affects_both_arms':True,'runtime_limits_changed':False})
save(root/'algorithm-source-lock.json',{'control_version':'HLD V7 frozen','candidate_version':'HLD V7 repair2 20261202',
 'runtime_sha256':sha(root/'runtime-final.tar.gz'),'sources':{arm:{name:hashlib.sha256(data).hexdigest() for name,data in files.items()} for arm,files in source_bytes.items()},'scripts':{name:hashlib.sha256(data).hexdigest() for name,data in script_bytes.items()},
 'arms':{'hld-old':{'critic':False,'compact_roles':False},'hld-new':{'critic':True,'compact_roles':True}},'v7_anchor_sha256':v7hash})
# Actual startup runs once with a zero-call admission budget during every keyless
# preflight. Both arms must reach the native budget-stop receipt before paid work.
p=root/'campaign.py';body=p.read_text();needle="if offline:env.pop('TAOTOKEN_API_KEY',None)"
assert needle in body;body=body.replace(needle,"if offline:env.pop('TAOTOKEN_API_KEY',None);env.update(ENTRY_ACCEPTANCE='1')");p.write_text(body)
p=root/'agents.py';body=p.read_text().replace('hld-v8-frozen','hld-v7-frozen-control').replace('hld-v91-efficiency-repair','hld-v7-repair2');p.write_text(body)
save(root/'configuration-change.json',{'previous_paired_per_task_cny':20,'current_both_arms_per_task_cny':20,'reason':'Same limits as the preceding paired V7 experiment; earlier historical runs used eight CNY. Only budget_ready telemetry is corrected in the common wrapper.','otherwise_same_profile':True})

for port in [40231,40232]:
 with socket.socket() as s:s.bind(('0.0.0.0',port))
files={p.name:sha(p) for p in root.iterdir() if p.is_file() and p.name not in ['ready.json','validation.json']}
save(root/'ready.json',{'passed':True,'files':files})
save(root/'validation.json',{'passed':True,'algorithm_identity':True,'diagnostic_selection_frozen':True,'paid_calls':0,'per_task_offline_preflight_required':True})
result=subprocess.run([str(root/'venv/bin/python'),str(root/'campaign.py')],cwd=root,capture_output=True,text=True)
assert result.returncode==0,result.stdout+result.stderr
print(json.dumps({'deployed':True,'root':str(root),'tasks':names,'algorithm':'paired V7 frozen vs HLD V7 repair2','calls':0}))
