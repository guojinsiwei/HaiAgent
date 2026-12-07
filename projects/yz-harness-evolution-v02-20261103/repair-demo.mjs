// Synthetic mechanism inputs only; all role outputs are injected through native apply.
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {SUZController} from './yz_source/src/controller.mjs';
import {write,sourceLock,freezeCuts,replay,promotionDecision,canonical} from './evolution.mjs';
import {diagnoseFrozenCuts,proposeObserved} from './observed-evolution.mjs';
const root=path.dirname(fileURLToPath(import.meta.url));
const images=[
  'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAI0lEQVR4nGP8//8/AymAiSTVDKMaiANMRKqDg1ENxACSNQAAVW0DHUvDbUgAAAAASUVORK5CYII=',
  'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAIElEQVR4nGP8z0AaYCJRPcOoBmIAE1GqkMCoBmIAyRoAQC4BH1m1rqAAAAAASUVORK5CYII=',
  'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAIUlEQVR4nGNkaGAgCTCRppxhVANRgIk4ZQgwqoEYQLIGALsfAKA4Z5P5AAAAAElFTkSuQmCC'];
export function makeObservedCut(task,{receipt='unknown',accepted=true,sameImage=false,earlyMonitor=false,completion=false}={}){
  const config={taskId:task,instruction:'Inspect the document',adaptiveRecovery:true,routeWindow:2,benchmark:'osworld'};
  const c=new SUZController(config);c.observe({base64:images[0]});
  c.context('critic','plan');c.apply('critic',{obligations:[{id:'G1',quote:'document',predicate:'Document inspected'}]},'plan');
  c.context('planner');c.apply('planner',{
    task_model:{problem:'Inspect document',environment:'viewer',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'Use viewer',mechanism:'Navigate items',target:'document',steps:['open item','read item'],
      progress_signal:'item visible',abandon_when:'viewer fails',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:.8,disposition:'retain',reason:'Viewer available',evidence_ids:[]}],reason:'Use viewer',evidence_ids:[]});
  const monitor=()=>{
    const eid=c.state.recent.at(-1);c.context('monitor');
    c.apply('monitor',{verdict:'progress',reason:'Injected visible synthetic item',evidence_ids:[eid],memories:[],
      latest_action:{evidence_id:eid,outcome:'effective',reason:'Injected synthetic expected item'}});
  };
  for(let index=1;index<=2;index++){
    c.propose({actions:[`pyautogui.click(${index},1)`],description:'Inspect synthetic item'});
    c.observe({base64:sameImage&&index===2?images[1]:images[index],receipt:{status:receipt,publicMessage:'Synthetic adapter receipt'}});
    if(index===1&&earlyMonitor)monitor();
  }
  if(accepted)monitor();
  if(completion)c.state.completionCandidate={reason:'Synthetic pending completion; must not skip planning'};
  return {schema_version:1,kind:'schedule_cut',synthetic:true,config,state:c.snapshot(),baseline_schedule:c.schedule()};
}
export async function demo(out){
  if(fs.existsSync(out))throw Error('demo destination must be fresh');
  const cases=[['development-unknown',{},{split:'development',label:'normal'}],
    ['holdout-unknown',{},{split:'holdout',label:'normal'}],
    ['holdout-failure',{receipt:'failure'},{split:'holdout',label:'problem'}],
    ['holdout-same-image',{sameImage:true},{split:'holdout',label:'problem'}],
    ['holdout-unreviewed',{accepted:false},{split:'holdout',label:'problem'}],
    ['holdout-completion',{completion:true},{split:'holdout',label:'problem'}],
    ['holdout-native-covered',{earlyMonitor:true},{split:'holdout',label:'normal'}]];
  const inputs=cases.map(([id,options,labels])=>{
    const filename=path.join(out,'inputs',id+'.json');write(filename,makeObservedCut('synthetic-'+id,options));
    return {path:filename,...labels};
  });
  freezeCuts(inputs,path.join(out,'frozen'));
  const manifest=path.join(out,'frozen/manifest.json'),runtime=path.join(root,'yz_source');
  const diagnosis=diagnoseFrozenCuts(manifest,runtime);write(path.join(out,'diagnosis.json'),diagnosis);
  const realCandidates=proposeObserved(diagnosis,sourceLock(runtime).sha256);
  if(realCandidates.length)throw Error('Synthetic data generated a production candidate');
  const candidate=proposeObserved(diagnosis,sourceLock(runtime).sha256,{allowSynthetic:true})[0];
  if(!candidate)throw Error('Synthetic positive control no longer activates');
  write(path.join(out,'candidate-mechanism-only.json'),candidate);
  const report=replay(manifest,candidate,runtime);write(path.join(out,'offline.json'),report);
  const oldPolicy={schema_version:1,kind:'defer_productive_route_review',max_deferrals:1,scope:{benchmarks:['osworld']}};
  const comparisons=inputs.map(entry=>{
    const cut=JSON.parse(fs.readFileSync(entry.path)),base=new SUZController({...cut.config,state:structuredClone(cut.state)});
    const old=new SUZController({...cut.config,state:structuredClone(cut.state),evolutionPolicy:oldPolicy,evolutionMode:'enforce'});
    const next=new SUZController({...cut.config,state:structuredClone(cut.state),evolutionPolicy:candidate.policy,evolutionMode:'enforce'});
    const before=canonical({evidence:next.state.evidence,transitions:next.state.transitions});
    const baseline=base.schedule(),v1=old.schedule(),v2=next.schedule();
    const preserved=before===canonical({evidence:next.state.evidence,transitions:next.state.transitions});
    if(!preserved)throw Error('Evidence mutated by strategy');
    return {task_id:cut.state.taskId,synthetic:true,baseline,v1,v2,evidence_unchanged:preserved,
      v2_reason:next.state.events.findLast(e=>e.type==='evolution_schedule_decision').reason};
  });
  write(path.join(out,'v1-v2-comparison.json'),comparisons);
  const promotion=promotionDecision(candidate,report,null,out);write(path.join(out,'promotion.json'),promotion);
  const result={version:'0.2.0',synthetic:true,tests:comparisons.length,
    changed_v1:comparisons.filter(r=>r.v1.plan!==r.baseline.plan).length,
    changed_v2:comparisons.filter(r=>r.v2.plan!==r.baseline.plan).length,
    evidence_unchanged:comparisons.every(r=>r.evidence_unchanged),production_candidates:realCandidates.length,
    promotion_accepted:promotion.accepted,real_model_calls:0,gui_actions:0,
    conclusion:'Unknown receipt no longer makes the policy unreachable. Semantic utility needs real matched calls and new observations.'};
  write(path.join(out,'RESULTS.json'),result);return result;
}
