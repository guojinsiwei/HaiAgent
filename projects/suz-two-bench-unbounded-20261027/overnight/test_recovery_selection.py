import ast,pathlib,unittest
module=ast.parse(pathlib.Path(__file__).with_name('recover_after_switch.py').read_text())
scope={}
exec(compile(ast.Module(body=[n for n in module.body if isinstance(n,ast.FunctionDef) and n.name=='select'],type_ignores=[]),'<selection>','exec'),scope)
class Selection(unittest.TestCase):
 def test_excludes_running_and_post_switch_failures(self):
  rows={'1':dict(stage='running',status='HTTP 429',finished=1),'2':dict(stage='engineering_failure',status='HTTP 429',finished=11),'3':dict(stage='engineering_failure',status='HTTP 429',finished=9)}
  self.assertEqual(scope['select'](rows,10,False),[('3','api-quota-rollover')])
 def test_web_requires_validated_and_repeat_is_blocked(self):
  rows={'285':dict(stage='engineering_failure'),'328':dict(stage='engineering_failure',recovered_api_rollover=True),'5':dict(stage='engineering_failure',error='VM boot failure')}
  self.assertEqual(scope['select'](rows,10,False),[])
  self.assertEqual(scope['select'](rows,10,True),[('285','web-r3')])
if __name__=='__main__':unittest.main()
