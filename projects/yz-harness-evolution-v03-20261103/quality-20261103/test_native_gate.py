"""Compare test-bridge proposal enrichment against the actual production method."""
import copy,json,os,pathlib,queue,sys,types,unittest
R=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'yz_source'))
if os.name=='nt':
    shim=types.ModuleType('fcntl')
    def forbidden(*a,**kw):raise AssertionError('accounting locks are outside this zero-model test')
    shim.flock=forbidden;shim.LOCK_EX=2;shim.LOCK_UN=8;sys.modules['fcntl']=shim
from python.runtime import ControllerBridge
from native_gate import enrich_proposal,enrich_rpc

def production_value(value,route_execution,hld_controls):
    c=ControllerBridge.__new__(ControllerBridge)
    c.route_execution=route_execution;c.hld_controls=hld_controls
    c.request_serial=0;c.rpc_timeout=5;c.startup_timeout=5;c.poisoned=False;c.strict_ids=True
    c.messages=queue.Queue();c._diagnostic=lambda *a,**kw:None
    sent=[]
    class Input:
        def write(self,line):
            v=json.loads(line);sent.append(v)
            c.messages.put(json.dumps({'ok':True,'request_id':v['request_id'],'result':{'allowed':True}}))
        def flush(self):pass
    c.process=types.SimpleNamespace(poll=lambda:None,stdin=Input())
    c.call('propose',value=value)
    return sent[-1]['value']

class Enrichment(unittest.TestCase):
    def test_exact_native_enrichment_and_caller_operation_override(self):
        for flags in [(False,False),(True,False),(False,True),(True,True)]:
            for actions in [['WAIT'],['DONE'],['FAIL'],
                            ['pyautogui.click(x=100,y=50) # model comment\npyautogui.typewrite("abc", interval=0.1)'],
                            ['import pyautogui\npyautogui.hotkey("ctrl","s")'],
                            ['pyautogui.scroll(-2)\ntime.sleep(1)']]:
                value={'actions':actions,'description':'model description','actionOperations':[{'op':'fake'}],
                       'objectiveCommand':'untrusted invented command'}
                original=copy.deepcopy(value)
                expected=production_value(value,*flags)
                actual=enrich_proposal(value,route_execution=flags[0],hld_controls=flags[1])
                self.assertEqual(actual,expected);self.assertEqual(value,original)
    def test_dynamic_or_non_gui_route_operations_rejected_like_native(self):
        for actions in [['os.system("anything")'],['pyautogui.click(x=unknown,y=0)'],['pyautogui.click(**anything)']]:
            with self.assertRaises((ValueError,TypeError)):production_value({'actions':actions},True,True)
            with self.assertRaises((ValueError,TypeError)):enrich_proposal({'actions':actions},route_execution=True,hld_controls=True)
    def test_other_rpc_operations_are_not_modified(self):
        kwargs={'value':{'action':'history','request':{'id':'E1'}}}
        self.assertIs(enrich_rpc('control',kwargs,{'hld_controls':True}),kwargs)

if __name__=='__main__':unittest.main(verbosity=2)
