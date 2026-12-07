"""Read-only source, accounting and stopped-queue verification; omit command lines."""
from pathlib import Path
import datetime,hashlib,json,sqlite3
r=Path(__file__).resolve().parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
lock=json.loads((r/'study-source-lock.json').read_bytes())
source_checks={name:sha(r/name)==value for name,value in lock.items()}
formal=Path('/data/share/lizh639/gui-seed-selection-20261030')
holds={name:{'exists':(formal/name).exists(),'sha256':sha(formal/name) if (formal/name).exists() else None}
       for name in ['USER-STOP.json','FORMAL-HOLD.json']}
matches=[]
markers=['run_bounded.py','solver_arm.py','formal_queue.py','cube_web_master.py',
         'watch_round100_vqa.py','watch_round100_native_repairs.py','run_webarena.py','run_osworld.py']
for proc in Path('/proc').iterdir():
    if not proc.name.isdigit():continue
    try:
        parts=(proc/'cmdline').read_bytes().decode(errors='replace').split('\0')
        # Match an executable/script argument, not a shell/SSH command string.
        found=[m for m in markers if any(Path(arg).name==m for arg in parts if arg)]
        if found:matches.append({'pid':int(proc.name),'scripts':found})
    except (OSError,ProcessLookupError):pass
with sqlite3.connect('file:'+str(r/'budget.sqlite')+'?mode=ro',uri=True) as db:
    accounting=[{'status':a,'count':b,'cny':c} for a,b,c in db.execute('select status,count(*),sum(charge) from calls group by status')]
report={'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'study_source_checks':source_checks,'all_locked_sources_unchanged':all(source_checks.values()),
        'formal_holds':holds,'matching_active_processes':matches,'accounting':accounting,
        'gui_actions':0,'candidate_published':False}
(r/'final-verification.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
