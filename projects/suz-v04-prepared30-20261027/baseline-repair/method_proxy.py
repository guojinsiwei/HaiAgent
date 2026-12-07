"""File IPC to the isolated host-side method process; no API key in containers."""
import base64,json,time,uuid
from pathlib import Path

def request(directory,op,**data):
    area=Path(directory)/'method-ipc';area.mkdir(exist_ok=True)
    identity=uuid.uuid4().hex;path=area/(identity+'.request.json')
    temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(dict(op=op,**data)));temporary.replace(path)
    response=area/(identity+'.response.json')
    deadline=time.monotonic()+1000
    while time.monotonic()<deadline:
        if response.exists():
            reply=json.loads(response.read_text())
            if not reply['ok']:raise RuntimeError(reply['error'])
            return reply['value']
        if (area/'service-exited.json').exists():raise RuntimeError('Isolated method service exited; preserve attempt')
        time.sleep(.1)
    raise TimeoutError('Isolated method service response timeout; preserve attempt')

def verify_runtime(directory):return request(directory,'probe')

class Counter:
    def __init__(self):self.spent=0;self.calls={}
    def update(self,row):self.spent=row['spent'];self.calls={i:None for i in range(row['calls'])}

class MethodProxy:
    def __init__(self,config,run_dir,**kwargs):
        self.directory=Path(run_dir);self.client=Counter();self.stopped=None;self.closed=False
        state=request(self.directory,'init',task_id=config['task_id'],max_steps=config['max_steps'])
        self.max_steps=state['max_steps'];self._system_prompt=state['system_prompt']
    @property
    def system_prompt(self):return self._system_prompt
    @system_prompt.setter
    def system_prompt(self,value):
        request(self.directory,'set_prompt',value=value);self._system_prompt=value
    def predict(self,instruction,obs,**kwargs):
        row=request(self.directory,'predict',instruction=instruction,screenshot=base64.b64encode(obs['screenshot']).decode())
        self.client.update(row);self.stopped=row['stopped']
        return row['raw'],row['actions'],row['info']
    def record_feedback(self,status='unknown',public_message=''):
        request(self.directory,'feedback',status=status,message=public_message)
    def close(self):
        if not self.closed:
            self.closed=True
            request(self.directory,'close')
