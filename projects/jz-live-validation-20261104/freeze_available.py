from pathlib import Path
import sys,json
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R/'runtime-r3/yz_source'))
from python.main_workflow_trace import freeze_main_trace
out=R/'validation-source-task2-enforce';saved=[];skipped=[]
for entry in sorted((out/'main-workflow-traces').glob('F*')):
    destination=out/('frozen-'+entry.name)
    if destination.exists():saved.append(entry.name);continue
    try:freeze_main_trace(out,entry.name,destination);saved.append(entry.name)
    except (ValueError,FileNotFoundError) as error:skipped.append({'frame':entry.name,'reason':str(error)})
print(json.dumps({'frozen':saved,'incomplete':skipped}))
