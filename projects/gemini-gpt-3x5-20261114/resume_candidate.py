"""Continue the held Gemini ADAS lane after the new-format pilot returns a legal action."""
import fcntl
import json
import subprocess
import sys
import time
from pathlib import Path

root=Path(__file__).resolve().parent
lane=root/"runs/gemini/webgames/adas"
pilot=lane/"click-cubed"
lock=(root/"gemini-adas-resume.lock").open("a")
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
while not (pilot/"gui.jsonl").exists():
    if (root/"STOP").exists() or (pilot/"result.json").exists():
        raise SystemExit("Pilot has not produced a valid GUI action")
    time.sleep(3)
rows=json.loads((root/"surf3.json").read_text())["tasks"]
for f,b,m,tid in rows:
    if (f,b,m)!=("gemini","webgames","adas") or (lane/tid.replace("/*","-all")).exists():
        continue
    if (root/"STOP").exists():
        break
    subprocess.run([sys.executable,"-B",str(root/"webgames.py"),"worker",f,m,tid])
