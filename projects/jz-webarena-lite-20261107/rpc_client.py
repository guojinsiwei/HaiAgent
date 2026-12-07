"""Opaque, centrally metered requests. Uncertain HTTP requests are never replayed."""
import json
import uuid
from pathlib import Path
import urllib.request


def rpc(config,path,body):
    request=urllib.request.Request(config['service']+path,data=json.dumps(body).encode(),
        headers={'Content-Type':'application/json','Authorization':'Bearer '+Path(config['token_file']).read_text().strip()})
    with urllib.request.urlopen(request,timeout=1800) as response:result=json.load(response)
    if not result.get('ok'):raise RuntimeError(result.get('error','broker rejected request'))
    return result['result']


class BrokerClient:
    live=True
    model='glm-5.3-flash'
    reasoning_effort='low'
    def __init__(self,config,arm,scope):
        self.config=config;self.arm=arm
        self.session=rpc(config,'/session',{'arm':arm,'scope':scope})['session']
        self.actual_requests=0;self.cost=0
        directory=Path(scope);directory.mkdir(parents=True,exist_ok=True)
        (directory/'rpc-session.json').write_text(json.dumps({'session':self.session,'service':config['service'],
            'server_evidence':'models/'+self.session,'model':self.model,'arm':arm},indent=2))
    def complete(self,role,messages):
        result=rpc(self.config,'/complete',{'session':self.session,'nonce':uuid.uuid4().hex,
                                        'role':role,'messages':messages})
        self.actual_requests=result['calls'];self.cost=result['cost']
        return result['value']
    def close(self):rpc(self.config,'/close',{'session':self.session})
