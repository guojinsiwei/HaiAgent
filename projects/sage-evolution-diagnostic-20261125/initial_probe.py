from pathlib import Path
import json
for name in ['sage-v4-v5-matched93-envfix-20261125','sage-v6-learning93-20261125']:
 r=Path('/data/share/lizh639')/name
 print(name)
 for f in ['status.json','stage-progress.json','deployment.json']:
  print(f,(r/f).read_text() if (r/f).exists() else None)
 print('completed', [str(p.relative_to(r)) for p in r.glob('learning/*/round-*/train/*/grade.json')])
