"""Deploy fresh V7 vs repaired CLI candidate with identical shared infrastructure."""
from pathlib import Path
import ast,base64,hashlib,json,subprocess

work=Path(__file__).resolve().parents[2]
local=work/'HLD_cli'
out=local/'verification/v7-cli-paired5-20261202';out.mkdir(exist_ok=True)
baseline=local/'.runtime/historical-baseline'
def sha(data):return hashlib.sha256(data).hexdigest()
assert sha((baseline/'src/full-integration.mjs').read_bytes())=='254de040efb63c4ed941b592808d4ad60ffc282ac20fb9ad072e2b2c5df3b448'
acceptance=json.loads((local/'verification/offline-repair-20261202/acceptance.json').read_text(encoding='utf-8'))
assert acceptance['counts']['failed']==0 and acceptance['counts']['total']>=19
suite=json.loads((local/'verification/offline-repair-20261202/suite-comparison.json').read_text(encoding='utf-8'))
assert suite['new_failures']==[]
for name,digest in acceptance['sourceHashes'].items():assert sha((local/'src'/name).read_bytes())==digest
history=json.loads((work/'reports/hld-recuris-interaction-audit-20261022/audit.json').read_text(encoding='utf-8'))['tb89_records']
names=['distribution-search','fix-git','db-wal-recovery','extract-moves-from-video','gcode-to-text']
selection={'population':sorted({r['task'] for r in history if r['arm']=='hld'}),'selected':names,
 'method':'Five previously measured tasks, fixed before new runs: three V7 successes and two V7 failures; fresh paired runs, not a random representative sample',
 'historical_v7':[r for r in history if r['arm']=='hld' and r['task'] in names]}
sources={}
for arm,folder in [('hld-old',baseline),('kz',local)]:
 sources[arm]={p.name:base64.b64encode(p.read_bytes()).decode() for p in sorted((folder/'src').glob('*.mjs'))}
selection['source_payload']=sources
(out/'selection.json').write_text(json.dumps({k:v for k,v in selection.items() if k!='source_payload'},indent=2),encoding='utf-8')
tree=ast.parse((local/'scripts/deploy-v8-random5.py').read_text(encoding='utf-8'))
remote=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='remote' for t in n.targets))
remote=remote.replace("root=home/'tb2-hld-v8-random5-20261201'","root=home/'tb2-hld-v7-cli-paired5-20261202'")
remote=remote.replace("root=root.with_name(root.name+'-r1')",'')
remote=remote.replace("selection=json.load(sys.stdin);names=selection['selected'];assert len(names)==5", "selection=json.load(sys.stdin);source_payload=selection.pop('source_payload');names=selection['selected'];assert len(names)==5")
remote=remote.replace("'task_count':5,'trial_count':5", "'task_count':5,'trial_count':10")
remote=remote.replace("'per_run_cny':8,'campaign_cny':40", "'per_run_cny':20,'campaign_cny':200")
remote=remote.replace("arms=['HLD v8 frozen']", "arms=['HLD V7 frozen','HLD V7 CLI repaired']")
remote=remote.replace('total_trials=5,max_trials_with_retry=5','total_trials=10,max_trials_with_retry=10')
remote=remote.replace("'per_arm':2", "'per_arm':1")
remote=remote.replace('Fresh random five V8 trials versus historical V7 selected effective attempts; temporal comparison, not concurrent paired runs',
 'Fresh paired V7 vs repaired V7 CLI candidate; same tasks, model, resources, limits and verifier; historical results retained separately')
remote=remote.replace("['campaign_cny']=40", "['campaign_cny']=200")
old="rows=[{'task':n,'arm':'hld-old','stage':'first','job':f'tb2v8r5-{i+1:02d}-hld-old-{n}','state':'pending'} for i,n in enumerate(names)]"
new="rows=[{'task':n,'arm':a,'stage':'first','job':f'tb2v7cli-{i+1:02d}-{a}-{n}','state':'pending'} for i,n in enumerate(names) for a in (['hld-old','hld-new'] if i%2==0 else ['hld-new','hld-old'])]"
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
v7hash='254de040efb63c4ed941b592808d4ad60ffc282ac20fb9ad072e2b2c5df3b448'
assert hashlib.sha256(source_bytes['hld-old']['full-integration.mjs']).hexdigest()==v7hash
with tarfile.open(base/'runtime-final.tar.gz') as archive:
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
 replacements={'kz/container-run.mjs':entry.encode(),'kz/.runtime/hld-old.patch.yml':oldconfig.encode(),'kz/.runtime/kz.patch.yml':candidateconfig.encode()}
 # The original common context overlay is identical for the two arms.
 context=archive.extractfile('kz/.runtime/hld-new-context.patch.yml').read().decode()
 assert 'efficiency' not in context.lower()
 with tarfile.open(root/'runtime-building.tar.gz','w:gz') as target:
  for member in archive:
   if any(member.name==arm+'/src' or member.name.startswith(arm+'/src/') for arm in source_bytes):continue
   if member.name in replacements:
    data=replacements[member.name];info=copy.copy(member);info.size=len(data);target.addfile(info,io.BytesIO(data))
   else:target.addfile(member,archive.extractfile(member) if member.isfile() else None)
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
save(root/'algorithm-source-lock.json',{'control_version':'HLD V7 frozen','candidate_version':'V7 CLI repaired 20261202',
 'runtime_sha256':sha(root/'runtime-final.tar.gz'),'sources':{arm:{name:hashlib.sha256(data).hexdigest() for name,data in files.items()} for arm,files in source_bytes.items()},
 'arms':{'hld-old':{'critic':False,'compact_roles':False},'hld-new':{'critic':True,'compact_roles':True}},'v7_anchor_sha256':v7hash})
# Actual startup runs once with a zero-call admission budget during every keyless
# preflight. Both arms must reach the native budget-stop receipt before paid work.
p=root/'campaign.py';body=p.read_text();needle="if offline:env.pop('TAOTOKEN_API_KEY',None)"
assert needle in body;body=body.replace(needle,"if offline:env.pop('TAOTOKEN_API_KEY',None);env.update(ENTRY_ACCEPTANCE='1')");p.write_text(body)
p=root/'agents.py';body=p.read_text().replace('hld-v8-frozen','hld-v7-frozen-control').replace('hld-v91-efficiency-repair','hld-v7-cli-repaired');p.write_text(body)
save(root/'configuration-change.json',{'historical_per_task_cny':8,'current_both_arms_per_task_cny':20,'reason':'Avoid the previously observed eight-CNY premature truncation; same cap for both fresh paired arms','otherwise_same_profile':True})
'''
remote=remote[:start]+build+'\n'+remote[end:]
remote=remote.replace('39831','40131').replace('39832','40132')
remote=remote.replace("'algorithm':'HLD v8 frozen'", "'algorithm':'paired V7 frozen vs repaired V7 CLI'")
cmd="python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(remote.encode()).decode()+"'))\""
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],input=json.dumps(selection),capture_output=True,text=True,timeout=300)
print(r.stdout);print(r.stderr[-2000:])
if r.returncode:raise RuntimeError('Deployment failed; inspect existing new directory before any retry')
(out/'deployed.json').write_text(r.stdout,encoding='utf-8')
