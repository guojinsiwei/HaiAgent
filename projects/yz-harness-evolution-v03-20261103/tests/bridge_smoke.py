"""Actual Python -> Node RPC config integration; no model or GUI."""
import pathlib,sys,tempfile,json,unittest,os,types
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'yz_source'))
# Production Linux accounting imports fcntl. This test never enters shared
# accounting: allow the import on Windows and fail if any lock is attempted.
if os.name=='nt':
    shim=types.ModuleType('fcntl')
    def forbidden(*args,**kwargs):raise AssertionError('budget locking is outside this bridge test')
    shim.flock=forbidden;shim.LOCK_EX=2;shim.LOCK_UN=8;sys.modules['fcntl']=shim
from python.runtime import ControllerBridge

class ContextBridge(unittest.TestCase):
    def test_modes_and_baseline_schedule(self):
        snapshots=[]
        for mode in (None,'shadow','enforce'):
            with tempfile.TemporaryDirectory(prefix='context-bridge-',dir=ROOT/'artifacts') as folder:
                cfg={'structured_context':True,'adaptive_recovery':True}
                if mode:cfg['context_evolution']={'schema_version':1,'mode':mode,'min_samples':2}
                bridge=ControllerBridge(folder,'bridge-context','Inspect the editor',cfg)
                try:
                    state=bridge.call('snapshot');schedule=bridge.call('schedule')
                    if mode:
                        self.assertEqual(state['contextEvolution']['config']['mode'],mode)
                        self.assertEqual(state['contextEvolution']['revision'],0)
                    else:self.assertNotIn('contextEvolution',state)
                    snapshots.append(schedule)
                finally:bridge.close()
        self.assertEqual(snapshots[0],snapshots[1]);self.assertEqual(snapshots[0],snapshots[2])

if __name__=='__main__':unittest.main(verbosity=2)
