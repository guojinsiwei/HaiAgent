from pathlib import Path
import json,time,collections
R=Path('/data/share/lizh639/zh-memory-ablation50-20261110')
def read(p):return json.loads(Path(p).read_text())
out={'at':time.time(),'root':str(R),'groups':{}}
for n in ['DEPLOYMENT.json','VERIFY.json','VERIFY-ABLATION.json','VERIFY-FRAME-BINDING.json','CORE-TESTS.json','source-lock.json','plan.json','initial-version.json','driver-start.json','launch.json','driver-status.json','completion.json']:
 if (R/n).exists():out[n]=read(R/n)
for variant in ['with_memory','without_memory']:
 root=R/'arms'/variant;group={'cases':[],'config':read(R/'configs'/(variant+'.json'))}
 for n in ['launch.json','status.json','completion.json','ENGINEERING-HOLD.json']:
  if (root/n).exists():group[n]=read(root/n)
 state=read(root/'train/registry/registry.json');active=state['versions'][state['active_version_id']]
 group['registry']={'active_version_id':active['version_id'],'graph':active['graph'],'task_experiences':len(active['task_experiences']),'collaboration_experiences':len(active['collaboration_experiences']),'training_trajectories':len(state['training_trajectories']),'versions':len(state['versions']),'candidates':dict(collections.Counter(c['status'] for c in state['candidates'].values()))}
 for p in (root/'train').glob('task-*/execution.json'):
  case=p.parent;episode=case/'episode';job=read(p);x={'case':str(case.relative_to(R)),'task_id':job['task']['task_id'],'source_version':job['version']['version_id'],'frames':len(list(episode.glob('frame-*.png'))),'responses':len((episode/'model-responses.jsonl').read_text().splitlines()) if (episode/'model-responses.jsonl').exists() else 0}
  for n in ['result.json','status.json','container.json']:
   if (episode/n).exists():x[n]=read(episode/n)
  if (case/'worker.json').exists():x['worker']=read(case/'worker.json')
  group['cases'].append(x)
 group['updates']=[{'path':str(p.relative_to(R)),'summary':read(p)} for p in root.glob('update-*/summary.json')]
 group['fragment_results']=[read(p) for p in (root/'fragment-evaluation').glob('fragment-*/result.json')]
 out['groups'][variant]=group
print(json.dumps(out,ensure_ascii=False))
