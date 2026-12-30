"""Run the original offline protocol tests with 1.4 as the high-arm fixture."""
import unittest,types,sys
from pathlib import Path
import settings200
assert settings200.TEMPS=={'high':1.4,'delta_v4':1.2,'rb':1.2}
def load_one(path,mod,n):
    s=Path(path).read_text()
    assert s.count("1.6")==n
    t=types.ModuleType(mod)
    t.__file__=str(Path(path).resolve())
    t.__package__=mod.rpartition('.')[0]
    sys.modules[mod]=t
    exec(compile(s.replace("1.6","1.4"),t.__file__,"exec"),t.__dict__)
    return unittest.defaultTestLoader.loadTestsFromModule(t)
if __name__=='__main__':
    if sys.argv[1:]==['second']:
        suite=load_one('maintenance/test_feedback.py','maintenance.test_feedback',1)
        expected=11
    else:
        suite=unittest.TestSuite([load_one('test_official_client.py','test_official_client',2),
                 load_one('test_recovery.py','test_recovery',4),
                 unittest.defaultTestLoader.loadTestsFromNames(['test_sse_merge','test_limit200'])])
        expected=28
    result=unittest.TextTestRunner().run(suite)
    assert result.wasSuccessful() and result.testsRun==expected
