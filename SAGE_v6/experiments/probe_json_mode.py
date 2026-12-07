"""One metered, non-GUI protocol capability probe; no implicit retry."""
from pathlib import Path
from server_command import run

CODE=r'''
import json,sys,pathlib,time
r=pathlib.Path('/data/share/lizh639/sage-v6-repair72-20261126')
sys.path[:0]=[str(r),str(r/'src')]
import runner,sage6
runner.configure()
actor=runner.client(sage6,'protocol_probe')
actor.role='repair'
try:
 reply=actor.client.chat.completions.create(model=actor.settings.model,temperature=0,
  reasoning_effort=actor.settings.reasoning_effort,response_format={'type':'json_object'},
  messages=[{'role':'system','content':'Return exactly one JSON GUI action object with kind and args. No prose or code.'},
   {'role':'user','content':'The preceding prose-only response was invalid. Represent waiting 1 second. Allowed action: {"kind":"wait","args":{"seconds":1}}.'}])
 text=reply.choices[0].message.content
 value=json.loads(text)
 assert value=={'kind':'wait','args':{'seconds':1}},repr(value)
 receipt=dict(verified=True,at=time.time(),model=reply.model,request_id=reply.id,
  usage=reply.usage.model_dump(),response=value,gui_calls=0,
  accounting='canonical shared ledger; protocol_probe assistance, excluded from benchmark project usage')
 (r/'JSON-MODE-PROBE.json').write_text(json.dumps(receipt,indent=2))
 print(json.dumps(receipt))
finally:actor.close()
'''

if __name__=='__main__':
 result=run("import subprocess,sys; p=subprocess.run(['/data/share/lizh639/sage-3.0.3-zhb186-20261120/.venv/bin/python','-c',sys.stdin.read()],capture_output=True,text=True); print(p.stdout); print(p.stderr,file=sys.stderr); sys.exit(p.returncode)",CODE,timeout=240)
 out=Path(__file__).resolve().parents[1]/'runs/retrain72-20261126/repair3'
 (out/'JSON-MODE-PROBE.json').write_text(result,encoding='utf-8')
 print(result)
