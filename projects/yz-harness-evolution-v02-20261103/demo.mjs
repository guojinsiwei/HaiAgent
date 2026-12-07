// Entirely synthetic mechanism demonstration: never eligible for promotion.
import fs from 'node:fs';
import path from 'node:path';
import {SUZController} from './yz_source/src/controller.mjs';
import {propose,sourceLock,write,hash,freezeCuts,replay,promotionDecision,registryUpdate} from './evolution.mjs';
import {fileURLToPath} from 'node:url';
const root=path.dirname(fileURLToPath(import.meta.url));
const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
export function makeCut(task,receipt='success'){
  const config={taskId:task,instruction:'Inspect the document',adaptiveRecovery:true,routeWindow:2,benchmark:'osworld'};
  const c=new SUZController(config);c.observe({base64:png});c.state.contractReady=true;
  c.context('planner');c.apply('planner',{
    task_model:{problem:'Inspect document',environment:'viewer',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'Use viewer',mechanism:'Navigate items',target:'document',
      steps:['open item','read item'],progress_signal:'item visible',abandon_when:'viewer fails',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:.8,disposition:'retain',reason:'viewer available',evidence_ids:[]}],
    reason:'Use viewer',evidence_ids:[]});
  for(let i=0;i<2;i++){
    c.propose({actions:[`pyautogui.click(${i+1},1)`],description:'Inspect item'});
    c.observe({base64:png,receipt:{status:receipt,publicMessage:'Synthetic test receipt'}});
  }
  c.context('monitor');c.apply('monitor',{verdict:'progress',reason:'Synthetic progress',evidence_ids:['E2'],memories:[],
    latest_action:{evidence_id:'E2',outcome:'effective',reason:'Synthetic expected item'}});
  c.planner.queue('route_window',['E1','E2']);
  return {schema_version:1,kind:'schedule_cut',synthetic:true,config,state:c.snapshot(),baseline_schedule:c.schedule()};
}
export async function demo(out){
  if(fs.existsSync(out))throw Error('demo destination must be fresh');
  const diagnosis={attempts:[{task_id:'synthetic-development',benchmark:'osworld',periodic_reviews:2,same_step_progress:2,
    explicit_success_receipts:2,source_sha256:hash('synthetic development trace')}]};
  const candidate=propose(diagnosis,sourceLock(path.join(root,'yz_source')).sha256)[0];
  write(path.join(out,'candidate.json'),candidate);
  const inputs=[['productive','success','normal'],['unknown','unknown','problem'],['failed','failure','problem']].map(([id,receipt,label])=>{
    const p=path.join(out,'cuts',id+'.json');write(p,makeCut('synthetic-'+id,receipt));return {path:p,label,split:'holdout'};
  });
  freezeCuts(inputs,path.join(out,'frozen'));
  const report=replay(path.join(out,'frozen','manifest.json'),candidate,path.join(root,'yz_source'));
  write(path.join(out,'offline.json'),report);
  const decision=promotionDecision(candidate,report,null,out);write(path.join(out,'promotion.json'),decision);
  registryUpdate(path.join(out,'registry.json'),candidate,'shadow');
  const result={synthetic:true,offline_passed:report.passed,changed:report.rows.filter(r=>r.changed).length,
    unchanged:report.rows.filter(r=>!r.changed).length,promotion_accepted:decision.accepted,model_calls:0,gui_actions:0,
    note:'Mechanism demonstration only; the productive branch stops at needs_interaction. No subsequent historical frames replayed.'};
  write(path.join(out,'result.json'),result);return result;
}
