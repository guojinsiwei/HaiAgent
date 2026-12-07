"""Small no-network runtime check; the full mechanism suite is a release gate."""
import io,json,tempfile
from pathlib import Path
from PIL import Image
from .common_executor import CommonOpenCUA

def verify_runtime(directory):
    class Fake:
        testing=True
        calls={}
        def complete(self,role,payload):
            assert role=='solver'
            return '## Thought:\nOffline transport check.\n## Action:\n```python\npyautogui.press("esc")\n```'
    data=io.BytesIO();Image.new('RGB',(640,480),'white').save(data,format='PNG')
    with tempfile.TemporaryDirectory() as tmp:
        a=CommonOpenCUA(dict(task_id='preflight',solver_model='glm-5.3-flash',role_model='glm-5.3-flash',
            max_steps=100,max_output_tokens=1024,external_vlm_adapter=True,coordinate_type='absolute'),tmp,Fake())
        for _ in range(3):
            _,actions,_=a.step('Offline synthetic transport check',{'screenshot':data.getvalue()}, {})
            assert actions==["pyautogui.press('esc')"]
        a.close()
    Path(directory,'runtime-preflight.json').write_text(json.dumps(dict(passed=True,
        executor='OpenCUA',offline_solver_steps=3,model_calls=0,cpu_only=True)))
