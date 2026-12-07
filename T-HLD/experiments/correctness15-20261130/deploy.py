from pathlib import Path
import hashlib,io,json,shutil,socket,tarfile
R=Path(__file__).resolve().parent
OLD=Path('/mnt/data3/surf3/thld-tb2-full89-20261127')
assert socket.gethostname()=='l20-G8600-V7'
assert not (R/'ready.json').exists()
ready=json.loads((OLD/'ready.json').read_text())
priority=['code-from-image','tune-mjcf','portfolio-optimization','count-dataset-tokens','largest-eigenval']
pool=[s for s in ready['tasks'] if 'recuris50' in s['base']]
chosen=[next(s for s in pool if s['task']==t) for t in priority]
chosen += [s for s in pool if s['task'] not in priority][:10]
assert len(chosen)==15
history=[]
original=json.loads((R/'hld-original50.json').read_text())
for s in chosen:
    base=Path(s['base']);task=s['task']
    for n,d in s['task_pins'].items():assert hashlib.sha256((base/'dependencies/official/tasks'/task/n).read_bytes()).hexdigest()==d
    results=[r for r in original if r['job'].endswith('-hld-'+task)]
    assert len(results)==1,(task,len(results))
    history.append(dict(task=task,**results[0]))
(R/'historical-hld.json').write_text(json.dumps(history,indent=2))
for n in ['worker.py','agents.py','entry_harbor.py','environment_start.py','storage_guard.py','migrated_proxy.py']:shutil.copy2(OLD/n,R/n)
for n in ['venv','tools']:(R/n).symlink_to(OLD/n,target_is_directory=True)
source=json.loads((R/'source.json').read_text())
entry="""import {runTask} from './thld/src/dsh.mjs';
let raw='';for await(const c of process.stdin)raw+=c;
const input=JSON.parse(raw);process.env.THLD_MODEL_KEY=input.key;
const result=await runTask({task:input.task,directory:'/logs/agent/thld',cwd:process.cwd(),
 policySource:{kind:'baseline',version:'T-HLD-0.3.0-hld-matched'},
 model:{profile:'hld-matched',provider:'taotoken',model:'deepseek-flash',api:'anthropic-messages',baseURL:'https://api.taotoken.net/token',apiKeyEnv:'THLD_MODEL_KEY',contextWindow:128000,maxTokens:16384,temperature:0,thinking:false,reasoningEfforts:{off:'off',high:'high'}},
 limits:{profile:'hld-matched',maxTools:600,maxTokens:null,inputCeilingTokens:128000,maxCostMicroCny:8000000,auxiliaryMaxOutputTokens:16384,maxOutputTokens:16384,requestTimeoutMs:180000,timeoutMs:7200000}});
console.log(JSON.stringify({status:result.status,tokens:result.usage.accountedTokens}));
"""
replacements={'thld/src/'+n:s.encode() for n,s in source.items()};replacements['thld-entry.mjs']=entry.encode()
seen=set()
with tarfile.open(OLD/'runtime.tar.gz') as old,tarfile.open(R/'runtime.tar.gz','w:gz') as new:
 for member in old:
    if member.name in replacements:
        data=replacements[member.name];member.size=len(data);new.addfile(member,io.BytesIO(data));seen.add(member.name)
    else:new.addfile(member,old.extractfile(member) if member.isfile() else None)
 for name in set(replacements)-seen:
    data=replacements[name];m=tarfile.TarInfo(name);m.size=len(data);new.addfile(m,io.BytesIO(data))
for n in ['state','logs']:(R/n).mkdir()
ready.update(tasks=chosen,total_tasks=15,fresh_tasks=15,concurrency=5,campaign_microcny=120000000,method='T-HLD-0.3.0-hld-matched',comparison='Historical HLD original paired50, not THLD or Recuris',source_sha256={n:hashlib.sha256(s.encode()).hexdigest() for n,s in source.items()})
ready['deployment_sha256']={n:hashlib.sha256((R/n).read_bytes()).hexdigest() for n in ['runtime.tar.gz','worker.py','agents.py','entry_harbor.py','environment_start.py','storage_guard.py','coordinator.py']}
(R/'ready.json').write_text(json.dumps(ready,indent=2))
print(json.dumps(dict(deployed=True,tasks=[s['task'] for s in chosen],historical=len(history),unknown=[x['task'] for x in history if x['usage'].get('unknownUsageRequests')],paid_calls=0)))
