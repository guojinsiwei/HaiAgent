from pathlib import Path
import json,hashlib,subprocess
R=Path(__file__).parent
p=R/'worker.py';s=p.read_text()
s=s.replace("text.startswith(original_guidance['system']+'\\n')","any(text.startswith(prefix+'\\n') for prefix in (preview['system'],original_guidance['system']))")
s=s.replace("found.append(json.loads(text[len(original_guidance['system'])+1:]));block['text']='<FROZEN_GUIDANCE>'","prefix=next(prefix for prefix in sorted((preview['system'],original_guidance['system']),key=len,reverse=True) if text.startswith(prefix+'\\n'));found.append(json.loads(text[len(prefix)+1:]));block['text']='<FROZEN_GUIDANCE>'")
p.write_text(s)
C=Path('/data/share/lizh639/gui-seed-selection-20261030')
lock={}
for arm,base in [('A',C/'engineering-expanded-20261102/baseline/yz_source'),('B',R/'candidate/yz_source')]:
 lock[arm]={str(p.relative_to(base)):hashlib.sha256(p.read_bytes()).hexdigest() for p in base.rglob('*') if p.suffix in ('.mjs','.py') and '__pycache__' not in p.parts}
(R/'code-lock.json').write_text(json.dumps(lock))
node=str(C/'environments/osworld/yz/.venv/bin/node')
for case in sorted((R/'fixtures').iterdir()):subprocess.run([node,str(R/'controller.mjs'),'preview',case.name],check=True)
