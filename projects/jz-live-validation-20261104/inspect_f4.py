from pathlib import Path
import json
R=Path(__file__).resolve().parent
p=R/'validation-source-task2-enforce/frozen-F4'
s=json.loads((p/'controller.json').read_bytes())
print(json.dumps({'step':s['step'],'contractReady':s.get('contractReady'),'feedback_length':len(s.get('feedback',[])),
    'feedback':s.get('feedback',[])[-1:],'prefix_roles':[v['role'] for v in json.loads((p/'main-prefix.json').read_bytes())],
    'pendingAction':s.get('pendingAction'),'freeze':json.loads((p/'freeze.json').read_bytes())},ensure_ascii=False))
