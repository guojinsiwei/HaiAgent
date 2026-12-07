// Frozen local role evaluation. There is deliberately no observe/action execution RPC.
import fs from 'node:fs';
import path from 'node:path';
import readline from 'node:readline';
import {fileURLToPath} from 'node:url';
import {SUZController} from './controller.mjs';
import {validateCollaborationConfig,COLLABORATION_RULES,COLLABORATION_REVIEW_RULES} from './collaboration-experience.mjs';
import {sourceLock} from '../../lib/source-lock.mjs';
import {reserveMemories} from './gui-context.mjs';
process.env.HLD_PLANNER_PROTOCOL='2';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
let controller,referenceController,workflowScope=false;
for await(const line of readline.createInterface({input:process.stdin,crlfDelay:Infinity})) {
  try {
    const r=JSON.parse(line);let result;
    if(r.op==='init') {
      if(controller)throw Error('already initialized');
      if(sourceLock(root).sha256!==r.runtime_sha256)throw Error('runtime source changed');
      const read=file=>JSON.parse(fs.readFileSync(path.join(r.fixture_dir,file),'utf8'));
      const cfg=read('config.json'),state=read('controller.json');
      if(state.halted)throw Error('terminal snapshot cannot enter a live frozen role step');
      delete state.contextEvolution;delete state.harnessEvolution;
      // Preserve same-task handoffs and history for both arms. Current context
      // filters old handoffs by the experience IDs retained by each version.
      workflowScope=r.intervention_scope==='workflow';
      if(r.version.workflow&&!workflowScope)throw Error('workflow scope required');
      if(r.version.execution_policy&&!['execution_policy','workflow'].includes(r.intervention_scope))throw Error('execution-policy scope required');
      const make=(collaborationEvolution)=>{
      const restored=structuredClone(state);restored.collaborationEvolution=collaborationEvolution;
      // Evaluation explicitly starts a new intervention at the archived role
      // boundary; it must not resume another version's in-flight graph token.
      const priorWorkflow=restored.workflowExecution;
      if(workflowScope)delete restored.workflowExecution;
      const instance=new SUZController({taskId:state.taskId,instruction:state.instruction,state:restored,collaborationEvolution,
        hldCritic:cfg.hld_critic??false,plannerContract:cfg.planner_contract??false,reliableEvidence:cfg.reliable_evidence??false,
        structuredContext:cfg.structured_context??false,routeExecution:cfg.route_execution??false,hldControls:cfg.hld_controls??false,
        goalPolicyV061:cfg.goal_policy_v061??false,contextBudget:{maxChars:cfg.context_max_chars??24000,memoryChars:cfg.context_memory_chars??8000},
        semanticCompletionAudit:cfg.semantic_completion_audit??false,activeVerification:cfg.active_verification??true,
        adaptiveRecovery:cfg.adaptive_recovery??false,routeFeedback:cfg.route_feedback??true,
        monitorEvery:cfg.monitor_every??2,routeWindow:cfg.route_window??8});
      instance.restoreFrames([...state.frames,...(state.transientFrames??[])].map(f=>({...f,
        base64:fs.readFileSync(path.join(r.fixture_dir,'frames',f.id+'.png')).toString('base64')})));
      if(workflowScope&&priorWorkflow)instance.event('workflow_evaluation_rebind',{
        prior_run_id:priorWorkflow.run_id,prior_graph_hash:priorWorkflow.graph_hash,prior_status:priorWorkflow.status});
      return instance;
      };
      const collaborationEvolution=validateCollaborationConfig({schema_version:1,mode:'enforce',version_id:r.version.policy_id,experiences:r.version.experiences,
        ...(r.version.execution_policy===undefined?{}:{execution_policy:r.version.execution_policy}),
        ...(r.version.workflow===undefined?{}:{workflow:r.version.workflow})});
      controller=make(collaborationEvolution);
      // Reconstruct the original pinned policy, including later generations.
      // Comparing every archive to a policy-free request would break evolution
      // after the first published generation.
      if(['execution_policy','workflow'].includes(r.intervention_scope))referenceController=make(validateCollaborationConfig(state.collaborationEvolution??null));
      result={ready:true,task_id:controller.taskId,
        intervention_system_suffix:'\n'+COLLABORATION_RULES+'\n'+COLLABORATION_REVIEW_RULES};
    } else {
      if(!controller)throw Error('init required');
      if(r.op==='snapshot')result=controller.snapshot();
      else if(workflowScope&&r.op==='schedule')result=controller.schedule();
      else if(r.op==='policy_sources'&&referenceController)result={
        memory:reserveMemories(referenceController.memory.state.items.map(item=>{
          const m={...item,applicability:referenceController.memory.applicability(item,'unknown:visual',{})};
          return referenceController.controls?referenceController.controls.memoryView(m,referenceController):m;
        }),Number.MAX_SAFE_INTEGER).shown,
        evidence:referenceController.state.evidence};
      else if(r.op==='context_native'&&referenceController&&['planner','monitor'].includes(r.role)&&r.stage==null)result=referenceController.context(r.role);
      else if(r.op==='context'&&(workflowScope?['planner','monitor','converter']:['planner','monitor']).includes(r.role)&&r.stage==null)result=controller.context(r.role);
      else if(r.op==='apply'&&(workflowScope?['planner','monitor','converter']:['planner','monitor']).includes(r.role)&&r.stage==null) {
        if(controller.state.halted)throw Error('task already halted');
        result=controller.apply(r.role,r.value);
      }
      else if(workflowScope&&r.op==='error'&&['planner','monitor','converter'].includes(r.role))result=controller.roleError(r.role,r.reason);
      else if(workflowScope&&r.op==='workflow_start')result=controller.workflowStart(r.value??{});
      else if(workflowScope&&r.op==='workflow_next')result=controller.workflowNext(r.value??{});
      else if(workflowScope&&r.op==='workflow_record')result=controller.workflowRecord(r.value??{});
      else throw Error('operation crosses frozen role boundary');
    }
    process.stdout.write(JSON.stringify({ok:true,result:result??null})+'\n');
  }catch(error){process.stdout.write(JSON.stringify({ok:false,error:String(error.message)})+'\n');}
}
