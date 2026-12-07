"""One persistent zero-model private-backend preflight, safe across SSH loss."""
import json
from pathlib import Path
import time
import urllib.request
import uuid

ROOT=Path('/data/share/lizh639/jz-live-validation-20261104/webarena-lite-solver-glm-20261107')

def rpc(path,body):
    req=urllib.request.Request('http://127.0.0.1:21984'+path,data=json.dumps(body).encode(),
        headers={'Content-Type':'application/json','Authorization':'Bearer '+(ROOT/'rpc-token').read_text().strip()})
    with urllib.request.urlopen(req,timeout=20) as response:value=json.load(response)
    if not value['ok']:raise RuntimeError(value['error'])
    return value['result']

def main():
    path=ROOT/'maintenance/engineering-repair/v6-preflight-init-repaired.json'
    assert not path.exists(),'inspect persisted job; do not create another preflight'
    state={'job_id':uuid.uuid4().hex,'status':'starting','model_calls':0,'agent_gui_actions':0,'started':time.time()}
    def save():path.write_text(json.dumps(state,indent=2))
    save();lease=None
    try:
        rpc('/lease/start',{'job_id':state['job_id'],'sites':['shopping_admin']})
        deadline=time.monotonic()+1800
        while time.monotonic()<deadline:
            value=rpc('/lease/poll',{'job_id':state['job_id']})
            state.update(status=value['status'],last_check=time.time());save()
            if value['status']=='ready':
                lease=value['result'];url=lease['urls']['shopping_admin']
                with urllib.request.urlopen(url,timeout=25) as response:assert response.status==200
                state.update(status='passed',lease=lease['lease'],url=url,seconds=time.time()-state['started']);save();break
            if value['status']=='failed':raise RuntimeError(value['error'])
            time.sleep(5)
        else:raise TimeoutError('job pending; preserve job and do not recreate it')
    except Exception as error:
        state.update(status='failed',error=type(error).__name__+': '+str(error),seconds=time.time()-state['started']);save()
    finally:
        if lease:
            try:rpc('/release',{'lease':lease['lease']});state['cleanup']='released'
            except Exception as error:state['cleanup_error']=str(error)
            save()
    print(json.dumps(state),flush=True)

if __name__=='__main__':main()
