"""Export final outputs in randomized order without arm/fee labels for rubric review."""
from pathlib import Path
import json,secrets,hashlib
r=Path(__file__).resolve().parent;progress=json.loads((r/'live-progress.json').read_bytes())
assert progress['status'] in ['finished','stopped_early']
rows=progress['completed'];order=list(range(len(rows)));secrets.SystemRandom().shuffle(order)
directory=r/'blind-review';directory.mkdir(exist_ok=False)
mapping={};packets=[]
for number,index in enumerate(order,1):
    row=rows[index];out=Path(row['output']);label=f'P{number:02d}'
    response_path=out/'adapted-response.txt'
    response=response_path.read_text() if response_path.exists() else None
    evaluation=row['result'].get('evaluation',{})
    packet={'label':label,'scene':'saved_product_attribute_check' if row['case'].startswith('citation') else 'storefront_entry',
            'response':response,'status':row['result']['status'],
            'native_parser_passed':evaluation.get('native_parser_passed'),
            'production_gate_passed':evaluation.get('production_gate_passed'),
            'actions':evaluation.get('actions'),'task_success':None}
    packets.append(packet);mapping[label]={k:row[k] for k in ['case','repeat','arm','output']}
    (directory/(label+'.json')).write_text(json.dumps(packet,ensure_ascii=False,indent=2)+'\n')
(r/'blind-mapping.json').write_text(json.dumps(mapping,indent=2)+'\n')
(directory/'packets.json').write_text(json.dumps(packets,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'packets':len(packets),'labels':[x['label'] for x in packets]}))
