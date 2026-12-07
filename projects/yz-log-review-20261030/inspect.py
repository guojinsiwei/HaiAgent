from pathlib import Path
import json,sys
R=Path(__file__).parent/'snapshot'
index=json.loads((R/'index.json').read_text())
task=sys.argv[1]; mode=sys.argv[2] if len(sys.argv)>2 else 'overview'
for e in index:
    if not e['task'].startswith(task):continue
    d=R/e['local']; c=json.loads((d/'controller.json').read_text()) if (d/'controller.json').exists() else {}
    print('\nSOURCE',e['source'],'selected',e['selected'])
    if mode=='overview':
        for n in ['result.json','official-eval.json']:
            if (d/n).exists(): print(n,(d/n).read_text()[:9000])
        print('goals',json.dumps(c.get('obligations'),ensure_ascii=False))
        print('review',json.dumps(c.get('review'),ensure_ascii=False))
        print('last semantic',json.dumps(c.get('semanticTrace',{}).get('records',[])[-3:],ensure_ascii=False))
    elif mode=='actions':
        for k,v in c.get('evidence',{}).items():
            print(k,json.dumps({x:v.get(x) for x in ['action','receipt_status','frame_ids']},ensure_ascii=False))
    elif mode=='route':print(json.dumps(c.get('routeExecution'),ensure_ascii=False,indent=2))
    elif mode=='events':
        for v in c.get('events',[]):
            if v.get('type') in ['structured_context_supplied','observation','action_dispatched','transition']:continue
            print(json.dumps(v,ensure_ascii=False))
    else:
        if not (d/'agent.jsonl').exists():continue
        a=[json.loads(x) for x in (d/'agent.jsonl').read_text().splitlines() if x.strip()]
        if mode=='rejects':
            for i,x in enumerate(a):
                if x.get('event') in ['role_protocol_rejected','solver_protocol_rejected']:
                    print('AT',i,json.dumps(x,ensure_ascii=False));print('PREVIOUS',json.dumps(a[max(0,i-2):i],ensure_ascii=False)[:12000])
        else:
            for i,x in enumerate(a):
                if (x.get('role')==mode and x.get('event')=='role_output') or (mode=='solver' and x.get('event')=='solver_output'):
                    print(i,json.dumps(x,ensure_ascii=False)[:10000])
