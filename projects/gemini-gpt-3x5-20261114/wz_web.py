"""Run the assigned WebGames episode with the WZ7 browser and frozen agents."""
import base64
import contextlib
import json
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent
assets=ROOT/"web-assets"
bench=ROOT.parent/"vab-webarena-lite-20261112"
family,method,tid=sys.argv[1:]
assert [family,"webgames",method,tid] in json.loads((ROOT/"wz7-web-transfer.json").read_text())
slug=tid.replace("/*","-all")
coordinate_retry=os.environ.get("GEMINI_VAB_ATTEMPT", "")
if coordinate_retry and (family != "gemini" or coordinate_retry != "coordinates-001"):
    raise ValueError("Invalid coordinate recovery attempt")
out=ROOT/(coordinate_retry or "runs")/family/"webgames"/method/slug
out.mkdir(parents=True,exist_ok=False)
wire=sys.stdout
sys.path[:0]=[str(bench),str(assets)]
from vab_baseline_method import AgentS3Method
from vab_vlaa_method import VLAAGUIMethod
import vab_baseline_method, wg_pointer
wg_pointer.install(vab_baseline_method)
runtime=ROOT.parent/"frozen-baselines-20261109/releases/v3/runtime"
count=0

def exchange(req):
    global count
    count+=1
    if count>150 or (ROOT/"STOP").exists():
        raise RuntimeError("Episode stopped at request boundary")
    if coordinate_retry:
        req=dict(req,coordinate_attempt=coordinate_retry)
    print(json.dumps(req),file=wire,flush=True)
    answer=json.loads(sys.stdin.readline())
    if "error" in answer:
        raise RuntimeError(answer["error"])
    with (out/"model-events.jsonl").open("a") as log:
        print(json.dumps({"at":time.time(),"role":req.get("role",method)}),file=log)
    return answer

def complete(role,payload):
    return exchange({"role":role,"payload":payload})["value"]

def agent_for(stack):
    if method in ("adas","aflow"):
        return lambda intent,png:exchange({"candidate":method,"instruction":intent,"png":base64.b64encode(png).decode()})["action"]
    if method=="zh-b":
        import vab_zhb_method as z
        original=z._verify_inputs
        def checked(release,seed,node):
            config,_=original(release,seed,node)
            raw=(assets/"b_evolved.json").read_bytes()
            assert hashlib.sha256(raw).hexdigest()=="ffeac6698da3fd728b42befac334a8effe2c344c6ac5ed9219abf7c5fa6ec8ac"
            return config,json.loads(raw)
        z._verify_inputs=checked
        agent=z.ZHBMethod(complete,runtime_root=z.RELEASE,directory=out/"graph")
    else:
        cls=AgentS3Method if method=="agent-s3" else VLAAGUIMethod
        agent=cls(complete,runtime_root=runtime)
    if hasattr(agent,"close"):
        stack.callback(agent.close)
    return agent.predict

def run():
    tasks=json.loads((assets/"base53.json").read_text())
    goal=next(x["description"] for x in tasks if x["id"]==tid)
    env=dict(os.environ,WG_CHROME=str(next((bench/"browsers").glob("*/chrome-linux/chrome"))))
    with contextlib.ExitStack() as stack:
        predict=agent_for(stack)
        browser=subprocess.Popen([sys.executable,"-Bu",str(assets/"browser.py"),tid],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,env=env)
        try:
            answer=""
            steps=0
            frame=json.loads(browser.stdout.readline())["image"]
            for _ in range(15):
                png=base64.b64decode(frame)
                (out/f"frame-{steps:02}.png").write_bytes(png)
                action=predict(goal+" Report the password shown on successful completion as your final answer.",png)
                if action["type"]=="stop":
                    answer=action["answer"]
                    break
                browser.stdin.write(json.dumps(action)+"\n")
                browser.stdin.flush()
                frame=json.loads(browser.stdout.readline())["image"]
                steps+=1
                with (out/"gui.jsonl").open("a") as log:
                    print(json.dumps(action),file=log)
            expected=json.loads((assets/"grader53.json").read_text())[tid]
            return dict(score=int(expected in answer),steps=steps,answer=answer)
        finally:
            browser.stdin.close()
            try:
                browser.wait(25)
            except subprocess.TimeoutExpired:
                browser.terminate()
                browser.wait(15)

with contextlib.redirect_stdout(sys.stderr):
    try:
        result=run()
    except Exception as error:
        import traceback
        traceback.print_exc()
        result=dict(score=None,error=str(error)[:500])
    (out/"result.json").write_text(json.dumps(dict(result,task=tid,method=method,family=family)))
