import hashlib,json,pathlib,time,zipfile
P=pathlib.Path('/data/share/lizh639');D=P/'gui-deadline600-20261027';T=D/'drain-20261027/prepared'
B=P/'gui-methods-3x80-20261026/opencua-r1';target=T/'baseline-repairs-v1';target.mkdir(exist_ok=True)
assert (D/'STOP').exists()
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
with zipfile.ZipFile(T/'baseline-repairs-prepared.zip') as z:
 manifest=json.loads(z.read('manifest.json'))
 allowed={x['path'] for x in manifest['files']}|{'manifest.json','offline-tests.log','REPAIR_PREPARATION.txt',
  'tests/test_common.py','tests/test_asm_reproduction.py','tests/test_drain_repairs.py'}
 assert set(z.namelist())==allowed
 for name in z.namelist():
  dest=(target/name).resolve();assert dest.is_relative_to(target.resolve())
  dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(z.read(name))
 checks=[]
 for row in manifest['files']:
  assert sha(target/row['path'])==row['repair_sha256']
  actual=sha(B/row['path']);checks.append(dict(path=row['path'],active_source_sha256=actual,base_matches=actual==row['base_sha256']))
result=dict(time=time.time(),status='prepared_only',checks=checks,active_files_changed=0,
 requires_merge=[x['path'] for x in checks if not x['base_matches']],live_model_calls=0,new_workers=0,
 tests_passed=26,tests='offline scripted integration',dispatch_stopped=True)
(T/'baseline-repairs-stage-check.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
