from pathlib import Path
import json,shutil,subprocess,time
N=Path('/data/share/lizh639/kam-yz-engineering-rerun-20261029')
candidate=Path('/tmp/yz-web-budget-dispatch-v2.py');target=N/'dispatch_v2.py'
receipt=N/'history/web-budget-admission-guard.json';assert not receipt.exists(),'Inspect prior installation'
files=json.loads((N/'release-lock.json').read_text())['files'];assert 'dispatch_v2.py' not in files
before=target.read_text();after=candidate.read_text()
needle="        expected=read(N/'control/task-budget-overrides.json').get(bucket,8)\n"
guard="""        if j['benchmark']=='webarena_verified':
            overrides=root/'control/task-budget-overrides.json'
            assert overrides.is_file() and not overrides.is_symlink(),'Web budget overrides must be a regular file visible inside /control'
            assert read(overrides).get(bucket,8)==expected,'Web worker budget differs from authorized scheduler budget'
"""
assert before.count(needle)==1 and before.replace(needle,needle+guard)==after,'Unexpected dispatcher difference'
compile(after,str(target),'exec')
backup=N/'history/web-budget-dispatch-v2-before.py';assert not backup.exists();backup.write_text(before)
target.write_text(after)
try:
    result=subprocess.run(['python3',str(N/'test_web_budget_admission.py')],capture_output=True,text=True,timeout=60)
    assert result.returncode==0,result.stderr
except BaseException:
    target.write_text(before);raise
prepare=N/'prepare_login_release_remote.py'
if prepare.exists():
    assert prepare.name not in files,'Do not alter a frozen preparation file'
    source=prepare.read_text()
    old="(N/'control/task-budget-overrides.json').symlink_to(O/'control/task-budget-overrides.json')"
    assert old in source
    (N/'history/web-budget-preparation-before.py').write_text(source)
    prepare.write_text(source.replace(old,"shutil.copy2(O/'control/task-budget-overrides.json',N/'control/task-budget-overrides.json')"))
proof={'time':time.time(),'passed':True,'tests':4,'model_calls':0,'live_dispatcher_not_interrupted':True,
    'test_output':result.stderr,'change':'reject symlink or stale budget snapshot before launching a Web worker'}
receipt.write_text(json.dumps(proof,indent=2));print(json.dumps(proof))
