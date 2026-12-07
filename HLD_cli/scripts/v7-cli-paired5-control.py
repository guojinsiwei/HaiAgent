"""Control only the fresh paired V7/candidate campaign."""
from pathlib import Path
source=(Path(__file__).parent/'v8-random5-control.py').read_text()
source=source.replace('tb2-hld-v8-random5-20261201-r1','tb2-hld-v7-cli-paired5-20261202')
source=source.replace('verification/v8-random5-20261201/status.json','verification/v7-cli-paired5-20261202/status.json')
source=source.replace("'task':r['task'],'state'", "'arm':r['arm'],'task':r['task'],'state'")
exec(compile(source,str(Path(__file__)),'exec'))
