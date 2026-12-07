from pathlib import Path
import json,subprocess,copy
R=Path(__file__).resolve().parent;RT=R/'runtime-r7'
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz');NODE=str(B/'.venv/bin/node')
def cli(*args):return json.loads(subprocess.check_output([NODE,str(RT/'cli.mjs'),*args],text=True))
registry=R/'registry-r7'
cli('init','--registry',str(registry),'--main-workflow','yes')
source=R/'task-1/collaboration-learning/source.json'
cli('ingest','--registry',str(registry),'--snapshot',str(source),'--provenance','production_snapshot')
records=[]
for directory in ('learning-recovery-r4/collaboration-learning','workflow-proposal-r4/collaboration-learning','workflow-from-notes-r4'):
    proposal=R/directory/'proposal.json'
    value=cli('propose','--registry',str(registry),'--proposal',str(proposal));records.append({'source':str(proposal),'version_id':value['id']})
expected=json.loads((R/'registry-r4/experience-store.json').read_bytes())
actual=json.loads((registry/'experience-store.json').read_bytes())
assert set(actual['versions'])==set(expected['versions']) and actual['active']==expected['active']
(R/'migration-r7.json').write_text(json.dumps({'runtime_sha256':actual['runtime_sha256'],'original_candidates_preserved':records,'active_unchanged':True},indent=2))
old=R/'workflow-evaluation-r6';new=R/'workflow-evaluation-r7';new.mkdir()
for file in ('task-original.json','task.json','model-config.json','ASSERTIONS.txt'):(new/file).write_bytes((old/file).read_bytes())
suite=json.loads((old/'suite.json').read_bytes())
for case in suite['task_cases']:
    for key in ('task_file','config_file'):case[key]=case[key].replace('workflow-evaluation-r6','workflow-evaluation-r7')
    case['environment']['cache_dir']=case['environment']['cache_dir'].replace('workflow-evaluation-r6','workflow-evaluation-r7')
(new/'suite.json').write_text(json.dumps(suite,indent=2))
config=json.loads((old/'background.json').read_bytes())
for key in ('registry','workspace','suite'):config[key]=config[key].replace('r6','r7')
(new/'background.json').write_text(json.dumps(config,indent=2))
print(json.dumps({'preserved_candidates':len(records),'runtime_sha256':actual['runtime_sha256']}))
