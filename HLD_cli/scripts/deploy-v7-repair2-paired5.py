"""Deploy fresh V7 vs repaired CLI candidate with identical shared infrastructure."""
from pathlib import Path
import ast,base64,hashlib,json,subprocess,sys

DRY_RENDER="--dry-render" in sys.argv
assert DRY_RENDER != ("--deploy" in sys.argv), "Use exactly one of --dry-render or --deploy"

work=Path(__file__).resolve().parents[2]
local=work/'HLD_cli'
out=local/'verification/v7-repair2-20261202';out.mkdir(exist_ok=True)
baseline=local/'.runtime/historical-baseline'
def sha(data):return hashlib.sha256(data).hexdigest()
assert sha((baseline/'src/full-integration.mjs').read_bytes())=='254de040efb63c4ed941b592808d4ad60ffc282ac20fb9ad072e2b2c5df3b448'
source_hashes={p.name:sha(p.read_bytes()) for p in sorted((local/'src').glob('*.mjs'))}
script_hashes={'restore-checkpoint.mjs':sha((local/'scripts/restore-checkpoint.mjs').read_bytes())}
gate_receipts={};gate_errors=[]
for name in ['offline-gate.json','paid-gate.json']:
 try:
  path=out/name;data=json.loads(path.read_text(encoding='utf-8'))
  assert data.get('passed') is True, name+' has not passed'
  assert data.get('sourceHashes')==source_hashes, name+' does not exactly match every current source file'
  assert data.get('scriptHashes')==script_hashes, name+' does not match the checkpoint helper'
  if name=='paid-gate.json':assert data.get('unknownRequests')==0, 'Unknown paid requests remain'
  gate_receipts[name]={'passed':True,'receipt_sha256':sha(path.read_bytes()),'sourceHashes':data['sourceHashes'],'scriptHashes':data['scriptHashes']}
  if name=='paid-gate.json':gate_receipts[name]['unknownRequests']=0
 except (AssertionError,OSError,ValueError) as error:
  gate_errors.append(str(error))
if not DRY_RENDER:assert not gate_errors, gate_errors
history=json.loads((work/'reports/hld-recuris-interaction-audit-20261022/audit.json').read_text(encoding='utf-8'))['tb89_records']
names=['distribution-search','fix-git','db-wal-recovery','extract-moves-from-video','gcode-to-text']
selection={'population':sorted({r['task'] for r in history if r['arm']=='hld'}),'selected':names,
 'method':'Five previously measured tasks, fixed before new runs: three V7 successes and two V7 failures; fresh paired runs, not a random representative sample',
 'historical_v7':[r for r in history if r['arm']=='hld' and r['task'] in names]}
sources={}
for arm,folder in [('hld-old',baseline),('kz',local)]:
 sources[arm]={p.name:base64.b64encode(p.read_bytes()).decode() for p in sorted((folder/'src').glob('*.mjs'))}
selection['source_payload']=sources
selection['script_payload']={'kz/scripts/restore-checkpoint.mjs':base64.b64encode((local/'scripts/restore-checkpoint.mjs').read_bytes()).decode()}
selection['gate_receipts']=gate_receipts
selection['historical_exposure']='Five previously measured diagnostic tasks; prior trajectories informed repairs. Not a held-out or representative estimate. Prior solutions and hidden graders are excluded from solver context.'
(out/'selection.json').write_text(json.dumps({k:v for k,v in selection.items() if k not in ['source_payload','script_payload']},indent=2),encoding='utf-8')
tree=ast.parse((local/'scripts/deploy-v8-random5.py').read_text(encoding='utf-8'))
remote=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='remote' for t in n.targets))
remote=remote.replace("root=home/'tb2-hld-v8-random5-20261201'","root=home/'tb2-hld-v7-repair2-paired5-20261202'")
remote=remote.replace("root=root.with_name(root.name+'-r1')",'')
remote=remote.replace("selection=json.load(sys.stdin);names=selection['selected'];assert len(names)==5", "selection=json.load(sys.stdin);source_payload=selection.pop('source_payload');script_payload=selection.pop('script_payload');gate_receipts=selection.pop('gate_receipts');names=selection['selected'];assert len(names)==5;assert all(gate_receipts[n]['passed'] for n in ['offline-gate.json','paid-gate.json']);assert gate_receipts['paid-gate.json']['unknownRequests']==0")
remote=remote.replace("'task_count':5,'trial_count':5", "'task_count':5,'trial_count':10")
remote=remote.replace("'per_run_cny':8,'campaign_cny':40", "'per_run_cny':20,'campaign_cny':200")
remote=remote.replace("arms=['HLD v8 frozen']", "arms=['HLD V7 frozen','HLD V7 repair2']")
remote=remote.replace('total_trials=5,max_trials_with_retry=5','total_trials=10,max_trials_with_retry=10')
remote=remote.replace("'per_arm':2", "'per_arm':1")
remote=remote.replace('Fresh random five V8 trials versus historical V7 selected effective attempts; temporal comparison, not concurrent paired runs',
 'Fresh paired V7 vs repaired V7 CLI candidate; same tasks, model, resources, limits and verifier; historical results retained separately')
remote=remote.replace("['campaign_cny']=40", "['campaign_cny']=200")
remote=remote.replace("protocol['budget']['campaign_cny']=200;save(root/'protocol.json',protocol)", """protocol['budget'].update(campaign_cny=200,per_run_cny=20,server_solver_seconds=7200,shared_requests=400,shared_tools=600)
protocol.update(source_by_arm={'hld-old':'bundle/hld-old (frozen HLD V7)','hld-new':'bundle/kz (HLD V7 repair2)'},historical_exposure=selection['historical_exposure'])
save(root/'protocol.json',protocol)""")
old="rows=[{'task':n,'arm':'hld-old','stage':'first','job':f'tb2v8r5-{i+1:02d}-hld-old-{n}','state':'pending'} for i,n in enumerate(names)]"
new="rows=[{'task':n,'arm':a,'stage':'first','job':f'tb2v7r2-{i+1:02d}-{a}-{n}','state':'pending'} for i,n in enumerate(names) for a in (['hld-old','hld-new'] if i%2==0 else ['hld-new','hld-old'])]"
assert old in remote;remote=remote.replace(old,new)
remote=remote.replace('campaign_limit_microcny=40000000,','campaign_limit_microcny=200000000,task_limit_microcny=20000000,')
remote=remote.replace("('total_trials=40','total_trials=5')","('total_trials=40','total_trials=10')")
old=" 'queue_policy.py':[(\"ARMS=('hld-old','hld-new')\",\"ARMS=('hld-old',)\"),('>=4','>=2')],"
new=" 'queue_policy.py':[('>=4','>=2'),(\"busy[r['arm']]<2\",\"busy[r['arm']]<1\")],"
assert old in remote;remote=remote.replace(old,new)
start=remote.index('# Archive contains frozen V8')
end=remote.index('for port in [39831,39832]:',start)
build=r'''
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
'''
remote=remote[:start]+build+'\n'+remote[end:]
remote=remote.replace('39831','40231').replace('39832','40232')
remote=remote.replace("'algorithm':'HLD v8 frozen'", "'algorithm':'paired V7 frozen vs HLD V7 repair2'")
remote=remote.replace('random_selection_frozen','diagnostic_selection_frozen')
# Compile the fully rendered remote program before any network or deployment.
compile(remote,'<repair2 remote deployment>','exec')
if DRY_RENDER:
 (out/'deployment-dry-render.py').write_text(remote,encoding='utf-8')
 result={'dry_render':True,'remote_connections':0,'remote_root':'/mnt/sdb/home/lizh639/tb2-hld-v7-repair2-paired5-20261202','ports':[40231,40232],'tasks':names,'trial_count':10,'concurrency':{'total':2,'per_arm':1},'gates_passed':not gate_errors,'gate_errors':gate_errors,'sourceHashes':source_hashes,'rendered_sha256':sha(remote.encode())}
 (out/'deployment-dry-render.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
 print(json.dumps(result));raise SystemExit(0)
cmd="python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(remote.encode()).decode()+"'))\""
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],input=json.dumps(selection),capture_output=True,text=True,timeout=300)
print(r.stdout);print(r.stderr[-2000:])
if r.returncode:raise RuntimeError('Deployment failed; inspect existing new directory before any retry')
(out/'deployed.json').write_text(r.stdout,encoding='utf-8')


