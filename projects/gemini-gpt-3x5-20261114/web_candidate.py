"""Connect frozen candidate programs to the benchmark's native screenshot protocol."""
import base64
import hashlib
import json
import socket
from pathlib import Path

BASE=Path("/mnt/data3/surf3/osworld-migration-20261112")
ROOT=Path(__file__).resolve().parent
FROZEN=BASE/"miniwob125-20261113/frozen"
POLICY=("Use only the visible screenshot. Return one JSON action. Allowed types are click "
        "(integer native x,y), hover (x,y), scroll (direction up/down), press (key), "
        "type (text), wait, finish (answer string). Do not use scripts or direct APIs.")


class WebCandidate:
    def __init__(self,method,complete):
        self.method=method
        self.complete=complete
        self.seq=0
        self.history=[]
        self.sock=socket.socket(socket.AF_UNIX)
        self.sock.settimeout(350)
        addr=ROOT/"sockets/adas.sock" if method=="adas" else BASE/"sockets/aflow.sock"
        self.sock.connect(str(addr))
        self.stream=self.sock.makefile("rwb")
        pins=json.loads((FROZEN.parent/"FREEZE.json").read_text())["files"]
        def read(name):
            b=(FROZEN/name).read_bytes()
            if hashlib.sha256(b).hexdigest()!=pins[name]:
                raise ValueError("Candidate hash mismatch")
            return b.decode()
        self.code=read("adas.py") if method=="adas" else {k:read("aflow-"+k+".py") for k in ("graph","prompt")}
        self.send({"method":method,"code":self.code})

    def send(self,value):
        self.stream.write(json.dumps(value).encode()+b"\n")
        self.stream.flush()

    def predict(self,instruction,png):
        from coordinate_protocol import validate
        image="data:image/png;base64,"+base64.b64encode(png).decode()
        obs=dict(width=1280,height=720,screenshot=image,history=self.history[-50:],feedback="")
        if self.seq==0:
            self.send(dict(code=self.code,task={"instruction":instruction}) if self.method=="adas" else {"task":{"instruction":instruction}})
        else:
            self.send({"ok":True,"result":{"observation":obs} if self.method=="aflow" else obs})
        self.seq+=1
        while True:
            packet=json.loads(self.stream.readline(8*1024**2))
            op=packet.get("method")
            args=packet.get("params",packet.get("args",{}))
            if op=="observe":
                result=obs
            elif op=="llm":
                messages=[{"role":"system","content":POLICY+(" Wrap the action in an action object." if self.method=="adas" else "")},*args["messages"]]
                user=next(m for m in reversed(messages) if m["role"]=="user")
                user["content"]=[{"type":"text","text":user["content"]},*[
                    {"type":"image_url","image_url":{"url":v}} for v in args["images"]]]
                for turn in range(2):
                    raw=self.complete(args["role"],{"messages":messages}).strip()
                    if raw.startswith("```") and raw.endswith("```"):
                        raw=raw.split("\n",1)[1][:-3]
                    try:
                        result=json.loads(raw)
                        action=result["action"] if self.method=="adas" else result
                        if action.get("type")=="finish":
                            validate({"type":"stop","answer":action.get("answer","")})
                        else:
                            validate(action)
                        break
                    except (AttributeError,KeyError,TypeError,ValueError):
                        if turn:
                            raise ValueError("Invalid GUI action after one format correction")
                        shape='{"action":{"type":"click","x":123,"y":45}}' if self.method=="adas" else '{"type":"click","x":123,"y":45}'
                        messages.append({"role":"user","content":"Format correction. Return one action in this shape: "+shape+". Choose the action for the screenshot."})
            elif op in ("act","finish"):
                action=args["action"] if op=="act" else {"type":"stop","answer":args.get("answer") or ""}
                validate(action)
                self.history.append(action)
                return action
            else:
                raise RuntimeError("Candidate exited before an action: "+str(packet)[:180])
            self.send({"ok":True,"result":result})

    def close(self):
        self.stream.close()
        self.sock.close()
