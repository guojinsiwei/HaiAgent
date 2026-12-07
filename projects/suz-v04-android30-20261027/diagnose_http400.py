"""At most two monitor-only transport probes charged to the original task cap."""
import copy,json,os,pathlib,subprocess,sys,time
P=pathlib.Path('/data/share/lizh639');R=P/'suz-semantic-3bench-20261027';N=P/'suz-v04-android30-20261027'
out=R/'environments/osworld/runs/suz/cb130f0d-d36f-4302-9838-b3baf46139b6';target=out/'transport-diagnostic-20261027';target.mkdir(exist_ok=True)
if (target/'cost-ledger.jsonl').exists():raise RuntimeError('Probe already attempted; do not replay')
js='''import fs from 'node:fs';
const R='/data/share/lizh639/suz-semantic-3bench-20261027';
const out=R+'/environments/osworld/runs/suz/cb130f0d-d36f-4302-9838-b3baf46139b6';
process.env.HLD_PLANNER_PROTOCOL='2';
const {SUZController}=await import('file://'+R+'/SUZ/src/controller.mjs');
const state=JSON.parse(fs.readFileSync(out+'/controller.json'));const cfg=JSON.parse(fs.readFileSync(out+'/run-config.json'));
const c=new SUZController({taskId:state.taskId,instruction:state.instruction,state,monitorEvery:cfg.monitor_every,routeWindow:cfg.route_window,semanticCompletionAudit:cfg.semantic_completion_audit});
c.restoreFrames(state.frames.map(f=>({...f,base64:fs.readFileSync(out+'/frames/'+f.id+'.png').toString('base64')})));
fs.writeFileSync(out+'/transport-diagnostic-20261027/context.json',JSON.stringify(c.context('monitor')));
'''
proc=subprocess.run(['node','--input-type=module','-'],input=js,text=True,capture_output=True,timeout=60)
assert proc.returncode==0,proc.stderr
ctx=json.loads((target/'context.json').read_text());cfg=json.loads((out/'run-config.json').read_text())
cfg.update(max_requests=2,max_seconds=240,bounded_response_recovery=False)
sys.path.insert(0,str(R/'SUZ'));from python.runtime import MeteredClient,RunStop
os.environ['SUZ_API_KEY']=(P/'suz-osworld30-20261024/secrets/api-key').read_text().strip()
meter=MeteredClient(cfg,target);results=[]
def request(context,label):
 content=[dict(type='text',text=json.dumps(context['payload'],ensure_ascii=False))]
 for image in context['images']:content.extend([dict(type='text',text='Screenshot '+image['id']),dict(type='image_url',image_url=dict(url=image['dataUrl']))])
 payload=dict(model=cfg['role_model'],temperature=0,max_tokens=cfg.get('role_max_tokens',cfg['max_output_tokens']),messages=[dict(role='system',content=context['system']),dict(role='user',content=content)])
 try:
  answer=meter.complete('monitor/transport-diagnostic/'+label,payload);(target/(label+'-response.txt')).write_text(answer)
  row=dict(label=label,images=len(context['images']),accepted=True)
 except RunStop as error:row=dict(label=label,images=len(context['images']),accepted=False,error=str(error))
 results.append(row);(target/'diagnostic-results.json').write_text(json.dumps(dict(results=results,original_task_budget_retained=True,extra_gui_actions=0,original_result_unchanged=True),indent=2))
 return row
first=request(ctx,'reconstructed-original')
if not first['accepted'] and 'HTTP 400' in first.get('error',''):
 reduced=copy.deepcopy(ctx);ids=set(list(reduced['payload']['evidence'])[:3]);evidence={k:v for k,v in reduced['payload']['evidence'].items() if k in ids};frames={reduced['payload']['frame_id']}
 for value in evidence.values():frames.update(value.get('frame_ids',[]))
 reduced['images']=[x for x in reduced['images'] if x['id'] in frames]
 reduced['payload'].update(evidence=evidence,memory=[])
 reduced['payload']['visual']['frames']=[x for x in reduced['payload']['visual']['frames'] if x['id'] in frames]
 request(reduced,'recent-three-transitions-only')
print(json.dumps(dict(results=results,accounted_cny=meter.spent,shared_original_budget=cfg['shared_budget'],model_actions_applied=0)))
