import sys,unittest,json
from pathlib import Path
native=Path(sys.argv[1]);out=Path(sys.argv[2])
sys.path[:0]=[str(native),str(native/'legacy/sources/bestfgs-project/src'),str(native/'legacy/compatibility/src'),str(native/'legacy/sources/bestfgs-project/tests')]
with out.with_suffix('.log').open('w') as f:
    result=unittest.TextTestRunner(stream=f,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromName('test_lean'))
summary=dict(tests=result.testsRun,failures=[str(t) for t,_ in result.failures],errors=[str(t) for t,_ in result.errors],skipped=[str(t) for t,_ in result.skipped])
out.write_text(json.dumps(summary,indent=2));print(json.dumps(summary,indent=2))
