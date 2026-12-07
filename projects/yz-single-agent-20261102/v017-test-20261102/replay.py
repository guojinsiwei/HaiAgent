import json,sys,copy,hashlib
from pathlib import Path
R=Path(__file__).resolve().parent;ROOT=R.parent
sys.path.insert(0,str(ROOT))
from yz_single import SingleAgent
SOURCE=ROOT/'v016-test-20261102'
rows=[]
for p in (SOURCE/'runs').glob('*/*/result.json'):
 old=json.loads(p.read_text());case,mode=old['id'],old['mode'];f=SOURCE/'fixtures'/case
 metadata=json.loads((f/'source.json').read_text())
 for name,sha in metadata['hashes'].items():assert hashlib.sha256((f/name).read_bytes()).hexdigest()==sha
 raw=json.loads((p.parent/'model-output.jsonl').read_text().splitlines()[0])['output']
 class Replay:
  def complete(self,role,payload):return raw
 cfg=json.loads((f/'config.json').read_text());cfg['allow_live']=False
 out=R/'production-replay'/case/mode;agent=SingleAgent(cfg,out,Replay())
 if old['kind']=='feedback':
  before=(f/'before.png').read_bytes();event=json.loads((f/'transition.json').read_text())
  agent.frames={'F0':{'sha256':hashlib.sha256(before).hexdigest()}}
  agent.observations=[{'screenshot':before}];agent.actions=[event['description']]
  agent.cots=[{'observation':'Archived actual F0','thought':'Actual archived executor action, not candidate execution','action':event['command']}]
  agent.rounds=1;agent.pending={'before_frame':'F0','actions':[event['command']],'route_id':None,'dispatched':True};agent.feedback=event['receipt']
  if mode=='frozen-memory':
   seed=SOURCE/'seeds'/case/'exploration.json';saved=json.loads(seed.read_text())
   for key in ('routes','memories','state','selection','provenance'):setattr(agent.exploration,key,saved[key])
 row={'id':case,'mode':mode,'old_gate_status':old['status'],'real_model_calls':0,'gui_actions':0,
      'raw_output_sha256':hashlib.sha256(raw.encode()).hexdigest()}
 try:
  _,actions,info=agent.predict((f/'instruction.txt').read_text(),{'screenshot':(f/'current.png').read_bytes()})
  row.update(status='gate_passed',actions=actions,checks=info['semantic']['selection']['memory_checks'])
 except BaseException as e:row.update(status='rejected',error=str(e))
 rows.append(row)
(R/'production-replay.json').write_text(json.dumps(rows,indent=2))
print(json.dumps(rows,ensure_ascii=False,indent=2))
