import json
import sys
from relay import complete, ROOT

family,method,tid=sys.argv[1:]
candidate=None
for line in sys.stdin:
    try:
        req=json.loads(line)
        responded=[]
        def call(role,payload):
            accounting = ROOT/"wz7-accounting"/family/method/tid
            if req.get("coordinate_attempt") == "coordinates-001" and family == "gemini":
                accounting = accounting/"coordinates-001"
            if family == "gemini" and (method in ("adas","aflow") or role == "solver"):
                from gemini_coordinates import visual_call
                accounting.mkdir(parents=True,exist_ok=True)
                value=visual_call(lambda name, body: complete(family,name,body,accounting),
                                  role,payload,accounting/"coordinate-map.jsonl")
            else:
                value=complete(family,role,payload,accounting)
            responded.append(role)
            return value
        if "candidate" in req:
            import base64
            from pathlib import Path
            sys.path.insert(0,"/mnt/data3/surf3/osworld-migration-20261112/vab-shard-20261114/school-root/vab-webarena-lite-20261112")
            from web_candidate import WebCandidate
            assert req["candidate"]==method and method in ("adas","aflow")
            if candidate is None:
                candidate=WebCandidate(method,call)
            reply={"action":candidate.predict(req["instruction"],base64.b64decode(req["png"])),
                   "model_responded":bool(responded)}
        else:
            reply={"value":call(req["role"],req["payload"])}
    except Exception as error:
        reply={"error":str(error)[:300]}
    print(json.dumps(reply),flush=True)
    if "error" in reply:
        break
if candidate is not None:
    candidate.close()
