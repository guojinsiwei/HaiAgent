import ast,json,logging,re,sys,tempfile,types,unittest,hashlib
from pathlib import Path
R=Path(__file__).resolve().parent
sys.path[:0]=[str(R/'source'),str(R/'source/yz_source'),str(R/'source/yz_source/tests')]
from python.compat import install_absolute_projector
from python.gui_normalize import validate_actions

def vendor():
    path=R/'source/yz_source/vendor/opencua/opencua_agent.py'
    node=next(n for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='project_coordinate_to_absolute_scale')
    ns=dict(ast=ast,re=re,logger=logging.getLogger('projection-test'),smart_resize=lambda **kw:(720,1280))
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(path),'exec'),ns)
    return types.SimpleNamespace(project_coordinate_to_absolute_scale=ns[node.name],smart_resize=ns['smart_resize'])

def call(code):return ast.parse(code).body[0].value
def values(code):
    c=call(code);return [ast.literal_eval(x) for x in c.args],{k.arg:ast.literal_eval(k.value) for k in c.keywords}

class ProjectionTests(unittest.TestCase):
    def setUp(self):self.module=vendor();install_absolute_projector(self.module)
    def project(self,code,mode='qwen25'):return self.module.project_coordinate_to_absolute_scale(code,640,360,mode)
    def test_reproduces_old_scroll_loss(self):
        broken=vendor().project_coordinate_to_absolute_scale('pyautogui.scroll(-5,x=100,y=200)',640,360,'qwen25')
        self.assertEqual(values(broken)[0],[])
        with self.assertRaisesRegex(ValueError,'explicit finite amount'):validate_actions([broken])
    def test_scroll_keeps_positional_amount_and_keyword_coordinates(self):
        self.assertEqual(values(self.project('pyautogui.scroll(-5,x=100,y=200)')),([-5],{'x':50,'y':100}))
    def test_scroll_all_positional_coordinates(self):
        self.assertEqual(values(self.project('pyautogui.scroll(-5,100,200)')),([-5,50,100],{}))
    def test_all_wheel_directions_and_keyword_amount(self):
        for method in ('scroll','hscroll','vscroll'):
            with self.subTest(method=method):
                self.assertEqual(values(self.project('pyautogui.'+method+'(clicks=-600,x=100,y=200)')),
                                 ([],{'clicks':-600,'x':50,'y':100}))
    def test_noncoordinate_arguments_and_embedded_text_preserved(self):
        text="pyautogui.scroll(-5,x=100,y=200)"
        self.assertEqual(values(self.project('pyautogui.write('+repr(text)+')')),([text],{}))
        self.assertEqual(values(self.project("pyautogui.click(100,200,3,0.2,'right')")),([50,100,3,0.2,'right'],{}))
    def test_original_projection_formulas_preserved(self):
        code='pyautogui.click(100,200)'
        for mode in ('relative','qwen25'):
            self.assertEqual(values(self.project(code,mode)),values(vendor().project_coordinate_to_absolute_scale(code,640,360,mode)))
    def test_absolute_and_no_coordinate_scroll_preserved(self):
        self.assertEqual(self.project('pyautogui.scroll(-5)', 'absolute'),'pyautogui.scroll(-5)')
        self.assertEqual(values(self.project('pyautogui.scroll(-5)')),([-5],{}))
    def test_missing_amount_and_duplicate_coordinates_rejected(self):
        for code in ('pyautogui.scroll(x=100,y=200)','pyautogui.scroll(-5,clicks=4)','pyautogui.click(1,2,x=3,y=4)'):
            with self.subTest(code=code),self.assertRaises(ValueError):self.project(code)
    def test_real_native_solver_adapter_preserves_scroll(self):
        from test_pair import PairTests
        from additive.graph import solver_seed_graph
        from test_runtime import response
        from test_five_roles import screenshot
        helper=PairTests();self.addCleanup(helper.doCleanups)
        def sender(payload):return response('## Thought:\nInspect further\n## Action:\nScroll\n```python\npyautogui.scroll(-5,x=100,y=100)\n```')
        with tempfile.TemporaryDirectory() as d:
            agent,meter=helper.agent(d,solver_seed_graph(),sender)
            result=agent.predict('inspect the page',{'screenshot':screenshot()})
            self.assertEqual(values(result[1][0])[0],[-5]);self.assertEqual(len(meter.calls),1)
            agent.close()

class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        node=next(n for n in ast.parse((R/'batch.py').read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='restore_progress')
        ns={'Path':Path,'read':lambda p:json.loads(Path(p).read_text()),'sha':lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()}
        exec(compile(ast.Module(body=[node],type_ignores=[]),'batch.py','exec'),ns);self.restore=ns['restore_progress']
        self.tasks=[{'task_id':str(i),'split':'train'} for i in range(4)]
    def terminal(self,tid,score):
        p=self.root/'cases/evolution'/tid/'episode';p.mkdir(parents=True)
        (p/'result.json').write_text(json.dumps({'task_id':tid,'status':'completed','official_score':score}))
        (p/'trajectory.json').write_text(json.dumps({'task_id':tid,'completed':True}))
        return {'pid':-1,'task':tid,'case':str(p.parent)}
    def test_adopts_zero_and_success_once_in_dispatch_order(self):
        prior={'results':[],'phase':'evolution','active':[self.terminal('0',0),self.terminal('1',1)],'pending_learning':[]}
        pending,batch,results,blocked=self.restore(self.root,self.tasks,prior)
        self.assertEqual([t['task_id'] for t in pending],['2','3']);self.assertEqual([r['official_score'] for r in results],[0,1])
        self.assertEqual([t['task_id'] for t in batch],['0','1']);self.assertIsNone(blocked)
    def test_retains_prior_results_and_incomplete_learning_batch(self):
        self.terminal('0',0);active=self.terminal('1',1)
        prior={'results':[{'task_id':'0','status':'completed','official_score':0}],'phase':'evolution','active':[active],'pending_learning':['0']}
        pending,batch,results,blocked=self.restore(self.root,self.tasks,prior)
        self.assertEqual(len(results),2);self.assertEqual([t['task_id'] for t in batch],['0','1']);self.assertEqual(len(pending),2)
    def test_missing_terminal_blocks_without_replaying_request(self):
        prior={'results':[],'phase':'evolution','active':[{'pid':-1,'task':'0','case':str(self.root/'cases/evolution/0')}],'pending_learning':[]}
        pending,batch,results,blocked=self.restore(self.root,self.tasks,prior)
        self.assertNotIn('0',[t['task_id'] for t in pending]);self.assertIsNotNone(blocked);self.assertEqual(results[0]['status'],'engineering_failure')
    def test_proven_fixed_scroll_error_keeps_null_and_only_continues_unstarted(self):
        active=self.terminal('0',None);path=Path(active['case'])/'episode/result.json'
        error="TypeError: scroll() missing 1 required positional argument: 'clicks'"
        path.write_text(json.dumps({'task_id':'0','status':'engineering_failure','official_score':None,'error':error}))
        prior={'results':[],'phase':'evolution','active':[active],'pending_learning':[]}
        proof={'0':{'error':error,'result_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}}
        pending,batch,results,blocked=self.restore(self.root,self.tasks,prior,proof)
        self.assertIsNone(blocked);self.assertEqual([t['task_id'] for t in pending],['1','2','3'])
        self.assertEqual(batch,[]);self.assertEqual(results[0]['status'],'engineering_failure');self.assertIsNone(results[0]['official_score'])
        proof['0']['result_sha256']='tampered'
        self.assertIsNotNone(self.restore(self.root,self.tasks,prior,proof)[3])

if __name__=='__main__':unittest.main()
