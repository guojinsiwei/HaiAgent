"""Read-only experiment-summary duration inventory; never read prompts or keys."""
import json,os
from pathlib import Path
roots=list(Path('/var/tmp').glob('lizh639-*'))
base=Path('/mnt/lizh639')
if base.exists():roots+=list(base.iterdir())
skip={'runtime','node_modules','.git','official','official-tasks','sources','src','venv','.venv','work','workspace','workspaces','rootfs','task-root','bestfgs-project','hai-project','dsh-home','sessions','tests','test_output','logs','agent','evidence'}
names={'summary.json','generation-summary.json','run-summary.json','final-summary.json','result.json','final.json'}
rows=[];seen=set();files=0;errors=0
for root in roots:
    if not root.is_dir():continue
    for folder,dirs,entries in os.walk(root,followlinks=False):
        dirs[:]=[d for d in dirs if d not in skip and not d.startswith(('.','venv','offline-','wrapper-accept-'))]
        for name in entries:
            if name not in names and not (name.startswith('summary') and name.endswith('.json')):continue
            path=Path(folder)/name
            try:
                resolved=str(path.resolve())
                if resolved in seen:continue
                seen.add(resolved)
                if path.stat().st_size>3000000:continue
                doc=json.loads(path.read_text());files+=1
                records=doc if isinstance(doc,list) else [doc]
                for record in records:
                    if not isinstance(record,dict):continue
                    for field in ('elapsed_seconds','seconds','duration_seconds','wall_time_seconds','duration_s','elapsed_s','wall_seconds'):
                        value=record.get(field)
                        if field=='wall_seconds' and not (record.get('classification') or record.get('stop_reason')):continue
                        if isinstance(value,(int,float)) and not isinstance(value,bool) and value>0:
                            rows.append(dict(seconds=value,field=field,task=record.get('task',record.get('task_id')),job=record.get('job',record.get('method')),stop=record.get('stop_reason',(record.get('classification') or {}).get('stop_reason')),path=str(path)));break
            except (OSError,ValueError):errors+=1
rows.sort(key=lambda r:r['seconds'],reverse=True)
by_family={}
for r in rows:
    family='longcli' if any(x in r['path'] for x in ('longcli','kz2-')) else 'lhtb' if 'lhtb' in r['path'] else 'tb4' if 'tb4' in r['path'] else 'other'
    by_family.setdefault(family,r)
print(json.dumps(dict(files_checked=files,records=len(rows),read_errors=errors,top=rows[:18],by_family=by_family),indent=2))
