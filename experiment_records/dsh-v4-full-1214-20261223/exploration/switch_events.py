import json,pathlib
P=pathlib.Path
def logs(f):
 for s in f.read_bytes().splitlines():
  yield json.loads(s)
for ident,relative in paths.items():
 d=P(relative)
 assert d.parts[0]=='runs' and d.parent.name=='delta_v4' and P('runs').resolve() in d.resolve().parents and (d/'official.json').exists()
 ids=[e['callId']for e in logs(d/'audit/dsh.jsonl') if e['type']=='tool_call']
 assert len(ids)==len(set(ids))
 files=list((d/'audit/device/kz').glob('*.jsonl'))
 assert len(files)==1
 for x in logs(files[0]):
  if x.get('event')=='semantic_route_switched':
   print(json.dumps([ident,'switch',x['to'],x['revision'],x['trigger']['kind'],x.get('reason','')[:200]]))
  if x.get('event')=='semantic_route_action':
   print(json.dumps([ident,'act',x['route_id'],ids.index(x['callId'])]))
