"""Zero-network execution-chain check, before booting any task environment."""
import base64,io,json,subprocess,tempfile
from pathlib import Path


def verify_runtime(directory):
    from PIL import Image
    from python.runtime import ControllerBridge
    from python.suz_agent import SUZAgent
    node='/usr/local/bin/node'
    version=subprocess.run([node,'--version'],capture_output=True,text=True,check=True,timeout=15).stdout.strip()
    buf=io.BytesIO();Image.new('RGB',(64,64),'white').save(buf,format='PNG');png=buf.getvalue()
    cfg={'task_id':'offline-runtime-check','mode':'opencua_baseline','solver_model':'glm-5.3-flash',
         'role_model':'glm-5.3-flash','max_steps':3,'max_output_tokens':1000,'coordinate_type':'absolute',
         'external_vlm_adapter':True,'semantic_completion_audit':True}
    class OfflineClient:
        spent=0
        calls={}
        def complete(self,role,payload):
            assert role=='solver'
            return '## Thought:\nOffline input transport check.\n## Action:\n```python\npyautogui.press("esc")\n```'
    with tempfile.TemporaryDirectory(prefix='suz-runtime-') as temp:
        agent=SUZAgent(cfg,Path(temp)/'baseline',client=OfflineClient(),node=node)
        try:
            for step in range(2):
                _,actions,info=agent.predict('Offline synthetic transport check',{'screenshot':png},step_idx=step)
                assert actions not in (['FAIL'],['DONE'],['WAIT']),info
                agent.record_feedback('unknown','Offline check; no physical action executed')
        finally:agent.close()
        bridge=ControllerBridge(Path(temp)/'roles','offline-roles','Offline role context check',cfg,node)
        try:
            bridge.call('observe',value={'base64':base64.b64encode(png).decode(),
                'receipt':{'status':'unknown','publicMessage':'Synthetic preflight'}})
            for role,stage in [('critic','plan'),('planner',None),('solver',None)]:
                context=bridge.call('context',role=role,stage=stage)
                assert context.get('images') and context.get('system')
        finally:bridge.close()
    Path(directory,'runtime-preflight.json').write_text(json.dumps({'passed':True,'node_version':version,
        'offline_solver_steps':2,'role_contexts':['critic.plan','planner','solver'],'model_calls':0},indent=2))
