from pathlib import Path
import sys,unittest,json,time
R=Path('/data/share/lizh639/zh-memory-ablation50-20261110');sys.path[:0]=[str(R/'source'),str(R/'source/tests')]
modules=['test_additive_actions','test_additive_agent','test_additive_graph','test_additive_learning','test_additive_parallel','test_additive_resume','test_cua_lite','test_fragments','test_protocol_adaptation','test_protocol_repair_contract','test_protocol_replay','test_solver_seed','test_zh_graph','test_zh_learning','test_zh_revision']
def flatten(s):
 for t in s:
  if isinstance(t,unittest.TestSuite):yield from flatten(t)
  else:yield t
tests=[]
for t in flatten(unittest.defaultTestLoader.loadTestsFromNames(modules)):
 if t.id()=='test_protocol_adaptation.AdaptationTests.test_real_failed_outputs':
  def skip(self):self.skipTest('external original production fixture not bundled')
  t.runTest=skip.__get__(t);t._testMethodName='runTest'
 tests.append(t)
def guard(event,args):
 if event in ['socket.connect','subprocess.Popen','os.system']:raise RuntimeError('Offline core tests may not invoke network or external commands')
sys.addaudithook(guard)
result=unittest.TextTestRunner(verbosity=1).run(unittest.TestSuite(tests));data={'at':time.time(),'run':result.testsRun,'passed':result.testsRun-len(result.failures)-len(result.errors)-len(result.skipped),'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped),'success':result.wasSuccessful(),'real_model_calls':0,'real_GUI_actions':0}
(R/'CORE-TESTS.json').write_text(json.dumps(data,indent=2));print(json.dumps(data));raise SystemExit(0 if result.wasSuccessful() else 1)
