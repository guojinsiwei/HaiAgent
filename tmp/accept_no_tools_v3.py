import hashlib,json,time,unittest
from pathlib import Path
import test_no_tools_supervisor
root=Path(__file__).resolve().parent
suite=unittest.defaultTestLoader.loadTestsFromModule(test_no_tools_supervisor)
with (root/'tests.log').open('w') as out:result=unittest.TextTestRunner(stream=out,verbosity=2).run(suite)
assert result.wasSuccessful() and not result.skipped
record={'passed':True,'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
    'skipped':len(result.skipped),'paid_model_calls':0,'time':time.time(),
    'hashes':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.glob('*.py')}}
(root/'acceptance.json').write_text(json.dumps(record,indent=2))
print(json.dumps(record))
