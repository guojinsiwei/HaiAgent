import hashlib,json,pathlib,zipfile
R=pathlib.Path(__file__).resolve().parent;B=R.parent/'gui-methods-3x80-20261026/opencua-r1';N=R/'baseline-repair'
files=['adapters/asm_reproduction.py','adapters/asm_opencua.py','adapters/transport.py','infra/runtime.py','opencua_base/python/suz_agent.py']
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
manifest=dict(status='prepared_only_not_applied_to_active_experiments',model_calls=0,gpu_used=False,
 budget_unchanged=True,no_reruns_authorized=True,retained_server_files=['infra/shared_budget.py','opencua_base/python/shared_budget.py','API config','all run results'],
 files=[dict(path=f,base_sha256=sha(B/f),repair_sha256=sha(N/f)) for f in files])
(R/'baseline-repair-manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
with zipfile.ZipFile(R/'baseline-repairs-prepared.zip','w',zipfile.ZIP_DEFLATED) as z:
 z.write(R/'baseline-repair-manifest.json','manifest.json')
 for f in files:z.write(N/f,f)
 for f in ['test_common.py','test_asm_reproduction.py','test_drain_repairs.py']:z.write(N/'tests'/f,'tests/'+f)
 z.write(N/'repair-tests.log','offline-tests.log')
 z.write(R/'REPAIR_PREPARATION.txt','REPAIR_PREPARATION.txt')
print(json.dumps(manifest))
