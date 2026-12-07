from pathlib import Path
import json
R=Path(__file__).resolve().parent/'validation-source-task2-enforce'
for frame in ('F0','F1','F2','F3'):
    d=R/('frozen-'+frame)
    if not d.exists():continue
    state=json.loads((d/'controller.json').read_bytes());prefix=json.loads((d/'main-prefix.json').read_bytes())
    last=state.get('recent',[])[-1:] or [None]
    print(json.dumps({'frame':frame,'feedback_index':len(state['feedback']),
      'latest_evidence':state.get('evidence',{}).get(last[0]),
      'monitor_outputs':[row['output'] for row in prefix if row['role']=='monitor'],
      'solver_outputs':[row['output'][-1100:] for row in prefix if row['role']=='solver']},ensure_ascii=False))
