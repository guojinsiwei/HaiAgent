"""One heldout case in the pinned OSWorld V2 KVM image."""
import json
import os
import runpy
from functools import partial
from pathlib import Path
import sys
from types import SimpleNamespace

from relay import complete, MODELS

family,method,tid=sys.argv[1:]
out=Path("/output")
root=Path("/share/home/surf3/osworld-v2-batch-20261111")
campaign=root/"formal-campaign-glm-FndKRCtH"
four=root/"four-methods-20261112"
sys.path[:0]=[str(four/"release"),str(campaign/"source"),str(campaign/"source/yz_source"),
              str(four/"fixed/runtime"),str(root),str(root/"source/OSWorld-V2-2026.08.08")]
import episode_runtime, method_adapter, admission
runpy.run_path("/runner/native-boot.py")["configure_cold_start"]()
from additive.protocol import decode_object
def read(p):
    return json.loads(Path(p).read_text())
def write(p,value):
    def encode_error(error):
        if isinstance(error, BaseException):
            return f"{type(error).__name__}: {error}"
        raise TypeError(f"Unexpected result field type {type(error).__name__}")
    Path(p).write_text(json.dumps(value,ensure_ascii=False,default=encode_error))


class Meter:
    def __init__(self,directory):
        self.directory=directory
        self.calls={}
        self.spent=0
        self.config={"model":MODELS[family],"max_output_tokens":8192,"max_requests":150,"max_seconds":7200}
        write(directory/"model-config.json",self.config)
    def complete(self,role,payload):
        if len(self.calls)>=150:
            raise RuntimeError("all-role model request limit reached")
        self.calls[len(self.calls)+1]={"role":role}
        return complete(family,role,payload,self.directory/"requests")


class Client:
    model=MODELS[family]
    reasoning_effort="low"
    def __init__(self,directory,*_):
        self.meter=Meter(Path(directory))
    def complete(self,role,messages):
        return decode_object(self.meter.complete(role,{"messages":messages}))
    def close(self):
        pass


host=SimpleNamespace(Client=Client,read=read,write=write,stopped=lambda:Path("/output/STOP").exists())
config=read(root/"prepared/B/config.json")
config.update(model=MODELS[family],allow_live=True)
version=read(campaign/"B/frozen-version.json")
if method=="zh-b":
    import full_adapter
    full_adapter.install(host,"osworld_v2")
else:
    code=None
    if method in ("adas","aflow"):
        import formal_host
        if not hasattr(formal_host,"_decode_adas_object"):
            formal_host._decode_adas_object=lambda value,decode:decode(value)
        import candidate_action_runtime
        candidate_action_runtime.install(method_adapter)
        frozen=Path("/frozen")
        code=(frozen/"adas.py").read_text() if method=="adas" else {
            k:(frozen/("aflow-"+k+".py")).read_text() for k in ("graph","prompt")}
        if candidate_action_runtime.contract_for(method,code)!=method:
            raise RuntimeError("Frozen candidate differs from the verified source")
    method_adapter.install(host,method.replace("-","_"),code)
    version={"version_id":"frozen-"+method}
split=read(root/"split.json")
assert tid in split["test"]
row=next(r for r in split["tasks"] if r["id"]==tid)
slot=admission.ColdSlot(Path("/new-campaign"))
slot.acquire()
try:
    result=episode_runtime.run_episode(root,row,config,version,out,host,
        native_factory=partial(admission.native_with_slot,slot=slot))
finally:
    slot.release()
result.update(model=MODELS[family],method=method)
result.pop("model_accounted_cny",None)
write(out/"result.json",result)
