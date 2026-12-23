import {readFileSync,readdirSync} from 'node:fs';
import {join} from 'node:path';
import {digest} from '../src/policy.mjs';
import {routeReviewPolicy} from '../src/review-timing.mjs';
import {readTransport} from '../infra/responses.mjs';

// A call is counted as applied only if a complete execution receipt belongs
// to the selected route AND the selected revision (including delayed jobs).
export function trace(events,job) {
  const pins=events.filter(e=>e.event==='delta_review_policy_loaded');
  const pin=pins[0];
  if (!pin || pins.some(p=>p.session!==pin.session || p.taskId!==job.task ||
      p.validationId!==job.experiment || p.sourceHash!==job.source ||
      p.policyId!==digest(routeReviewPolicy) || p.explorationId!==job.policyId ||
      p.monitorEnabled!==false || !p.criticEnabled || !p.semanticPlannerEnabled ||
      p.plannerProtocol!==3 || p.baseConfigId!==pin.baseConfigId))
    throw Error('Missing or mismatched solver binding');
  const states=new Set(), applied=new Set(), decisions=new Map(), selections=new Map();
  let adopted=0, switched=0, executed=0;
  for(const e of events) {
    if (e.session!==pin.session) throw Error('Mixed solver sessions');
    if(e.event==='evo_review_opportunity') states.add('repeated');
    if(e.event==='evo_decision') {
      if(decisions.has(e.decisionId) || (job.policy.rules[e.state]??'native')!==e.action)
        throw Error('Invalid policy decision');
      if(e.state) states.add(e.state);
      decisions.set(e.decisionId,e);
    }
    if(e.event==='evo_selection') {
      const d=decisions.get(e.decisionId);
      if(!d || d.action!==e.action || d.state!==e.state || d.revision+1!==e.revision ||
          selections.has(e.revision)) throw Error('Unbound selection');
      selections.set(e.revision,e);
      if(e.adopted) { adopted++; if(e.switched) switched++; }
    }
    if(e.event==='semantic_route_observation' && e.executed && e.complete) {
      const selection=selections.get(e.revision);
      if(selection?.adopted && selection.selected===e.route_id) {
        applied.add(selection.state);
        executed++;
        selections.set(e.revision,{...selection,adopted:false});
      }
    }
  }
  return {baseConfig:pin.baseConfigId,states:[...states],applied:[...applied],
    decisions:decisions.size,interventions:[...decisions.values()].filter(d=>d.action!=='native').length,
    adopted,switched,executed};
}

export function collect(dir,job,transportOptions) {
  const read=n=>JSON.parse(readFileSync(join(dir,n),'utf8'));
  const meta=read('run.json'), result=read('official.json');
  const llm=readTransport(dir,transportOptions);
  const versions=[...new Set(llm.versions.map(({role,count,...identity})=>digest(identity)))];
  if(meta.id!==job.id || meta.engineeringClean!==true || !/^[0-9a-f]{64}$/.test(meta.environment) ||
     result.id!==job.task || ![0,1].includes(result.score) || !llm.ok ||
     llm.experiment!==job.experiment || llm.task!==job.task || llm.arm!==job.arm ||
     !llm.roles.solver || versions.length!==1 || !llm.versions[0]?.returned)
    throw Error('Invalid official, environment or provider receipt for '+job.task);
  const kz=join(dir,'kz'),logs=readdirSync(kz).filter(n=>n.endsWith('.jsonl'));
  if(logs.length!==1) throw Error('Expected one solver journal');
  const entries=readFileSync(join(kz,logs[0]),'utf8').trim().split(/\r?\n/u).map(JSON.parse);
  return {...llm,modelId:versions[0],score:result.score,environment:meta.environment,...trace(entries,job)};
}
