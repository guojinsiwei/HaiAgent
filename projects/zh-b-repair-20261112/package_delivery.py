from pathlib import Path
import hashlib,json,zipfile
R=Path(__file__).parent
changes=['source/additive/fragments.py','source/additive/graph.py','source/additive/graph_admission.py','source/additive/evolution.py','source/yz_source/python/main_workflow_execution.py','source/yz_source/src/main-workflow.mjs','source/yz_source/tests/main-workflow.test.mjs','source/yz_source/tests/main-retrieval-receipt.test.mjs','source/yz_source/tests/test_main_workflow_native.py']
files={f'patch/{name}':R/'candidate'/name for name in changes}
for name in ['test_repair.py','test_pair.py']:files['tests/'+name]=R/'candidate'/name
names=['对比与修复说明.txt','同学部署交接.txt','zh_pair_maintenance.py','HISTORICAL-COMPARISON.json','PAIRED-COST-DETAILS.json','REAL-FRAGMENT-PROOF.json','DEPLOY-PREFLIGHT.json','FINAL-DELIVERY-VERIFY.json','RELEASE-SOURCE-LOCK.json','learning-tests.txt','native-tests.txt','node-tests.txt']
files.update({name:R/name for name in names})
manifest={'delivery_only':True,'production_activated':False,'tests_passed':63,'paid_model_calls':0,'real_GUI_actions':0,'complete_release':'/data/share/lizh639/zh-fullgraph-paired-20261111/releases/v5-b-audit-20261112','files':{name:hashlib.sha256(path.read_bytes()).hexdigest() for name,path in files.items()}}
(R/'DELIVERY-MANIFEST.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
files['DELIVERY-MANIFEST.json']=R/'DELIVERY-MANIFEST.json'
target=R/'ZH_B修复交付包.zip'
with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
 for name,path in files.items():z.write(path,name)
with zipfile.ZipFile(target) as z:
 assert z.testzip() is None
 for name,h in manifest['files'].items():assert hashlib.sha256(z.read(name)).hexdigest()==h
print(json.dumps({'path':str(target),'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'files':len(files)}))
