"""Local GUI protocol tests. Linux accounting flock is fail-closed, never simulated."""
import os,sys,types,unittest,contextlib
from unittest.mock import patch
from pathlib import Path
P=Path(__file__).resolve().parents[1];os.chdir(P)
sys.path[:0]=[str(P),str(P/'tests'),str(P/'.test-deps'),str(P.parent/'KM-critic-evidence-repair-20261029'/'.test-deps')]
if os.name=='nt':
    module=types.ModuleType('fcntl');module.LOCK_EX=2;module.LOCK_NB=4;module.LOCK_UN=8
    def forbidden(*args,**kwargs):raise AssertionError('Linux accounting locks cannot run in Windows GUI-only tests')
    module.flock=forbidden;sys.modules['fcntl']=module
names=sys.argv[1:] or ['test_stability','test_repair3','test_repair4','test_repair5','test_adaptive_recovery','test_runtime_faults','test_gui_controls','test_route_execution','test_structured_input','test_external_critic','test_reliable_execution','test_hld_critic','test_planner_evidence','test_gui_sync','test_sync_agent','test_repairs','test_visual','test_runtime','test_checkpoint','test_osworld_runner','test_wait_evidence','test_protocol_units','test_critic_repair_hints','test_yz_release','test_main_workflow_native','test_main_workflow_evaluation']
with contextlib.ExitStack() as stack:
    if os.name=='nt':
        # Runner tests use fake evaluators. SIGALRM is Linux-only and is not
        # part of this local GUI protocol test; never modify production guards.
        stack.enter_context(patch('python.run_osworld.guarded_evaluate',side_effect=lambda env,seconds:env.evaluate()))
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromNames(names))
sys.exit(not result.wasSuccessful())
