from pathlib import Path
import json
P=Path(__file__).resolve().parents[1]
def edit(file,old,new):
 p=P/file;s=p.read_text(encoding='utf-8');assert old in s,(file,old[:80]);p.write_text(s.replace(old,new,1),encoding='utf-8')
edit('src/controller.mjs',"import { TaskMemory }", "import {validObservation, selectedEvidence, evidenceCatalog, rememberAssessments} from './evidence-router.mjs';\nimport { TaskMemory }")
edit('src/controller.mjs','plannerContract=false, state = null','plannerContract=false, reliableEvidence=false, state = null')
edit('src/controller.mjs','this.hldCritic=hldCritic;this.plannerContract=plannerContract;', 'this.hldCritic=hldCritic;this.plannerContract=plannerContract;this.reliableEvidence=reliableEvidence;')
edit('src/controller.mjs','this.state.activeRoleErrors??={};', 'this.state.reliableEvidence=reliableEvidence;this.state.goalEvidence??={};this.state.requestedEvidence??=[];\n    this.state.lastPotentialWriteStep??=0;\n    this.state.activeRoleErrors??={};')
edit('src/controller.mjs','this.state.evidence[eid]=row;', '''if(this.reliableEvidence) {
        const previous=this.state.transitions.at(-2);
        if(pending.action.read_only===true&&pending.action.inspection!==true)
          row.observation_origin=previous?.action.inspection===true?previous.id:this.state.evidence[previous?.id]?.observation_origin??null;
        if(pending.action.read_only!==true)this.state.lastPotentialWriteStep=step;
      }
      this.state.evidence[eid]=row;''')
edit('src/controller.mjs','if(this.activeVerification&&pending.verification_check_id) {', 'if(this.activeVerification&&(pending.verification_check_id||this.reliableEvidence&&this.verification.state.phase===\'verifying\'&&validObservation(this.state,eid))) {')
edit('src/controller.mjs',"this.verification.observe(pending.verification_check_id,{id:eid,step,receipt:transition.receipt});", "this.verification.observe(pending.verification_check_id??this.verification.active()?.id,{id:eid,step,receipt:transition.receipt});")
edit('src/controller.mjs',"const transitions=[...new Set([", "const evidenceFrames=this.reliableEvidence&&role==='critic'?selectedEvidence(this.state,this.semantic.state):[];\n    const pinnedTransitions=evidenceFrames.flatMap(fid=>this.state.transitions.filter(t=>t.after===fid||this.state.transientFrames.some(f=>f.id===fid&&f.evidence_id===t.id)).map(t=>t.id));\n    const transitions=[...new Set([")
edit('src/controller.mjs','...recalledTransitions,...verificationRefs])];','...recalledTransitions,...verificationRefs,...pinnedTransitions])];')
edit('src/controller.mjs',"...keyframes.map(k=>k.id)]});", "...keyframes.map(k=>k.id),...evidenceFrames]});")
edit('src/controller.mjs','payload=criticPayload(payload,visual,keyframes);', '''payload=criticPayload(payload,visual,keyframes);
      if(this.reliableEvidence) {
        payload.proposed_answer=this.state.proposedAnswer??null;
        payload.answer_revision=this.state.answerRevision??0;
        payload.evidence_catalog=evidenceCatalog(this.state);
        payload.retained_goal_evidence=clone(this.state.goalEvidence);
        payload.evidence_rules='Retained bindings and retrieval hints are not verdicts. Inspect supplied raw images. Final-state evidence may be reused only when catalog fresh=true; historical facts may use F or T frames. Candidate answer is an untrusted deliverable, never proof.';
        system+='\\nFor missing archived pictures, return {decision:"retrieve",frame_ids:["F..."],reason:"which requirement needs them"}; use only IDs from evidence_catalog. No GUI actions occur during retrieval. For G0 use basis="goal_coverage" after all other obligations are met. For a response-only goal use basis="answer" and answer_revision from the payload, checking proposed_answer against cited raw screenshots. Never require a screenshot of an answer sent to the user. Historical_event may cite ordinary F frames or T frames linked to supplied E observations. Current-state goals can cite earlier raw evidence marked fresh=true; observation-only scrolling/waiting does not invalidate it. Lost evidence requires retrieval, not repetition of writes.';
        this.event('critic_evidence_supplied',{stage,frame_ids:visual.frames.map(f=>f.id),evidence_ids:visual.transitions.map(t=>t.id),answer_revision:this.state.answerRevision??0});
      }''')
edit('src/controller.mjs',"// Validation is pure: no partial accept/check closure if any field is invalid.", '''if(this.reliableEvidence&&answer.decision==='retrieve') {
          check(Array.isArray(answer.frame_ids)&&answer.frame_ids.length>0&&answer.frame_ids.length<=8&&txt(answer.reason),'retrieval needs 1-8 archived frames and reason');
          check(answer.frame_ids.every(id=>this.state.frames.some(f=>f.id===id)),'unknown archived frame');
          check(answer.frame_ids.some(id=>!this.state.supplied.critic.frame_ids.includes(id)),'requested evidence already supplied');
          this.state.requestedEvidence=[...new Set(answer.frame_ids)];
          this.event('critic_evidence_requested',{frame_ids:answer.frame_ids,reason:answer.reason});
          return this.schedule();
        }
        // Validation is pure: no partial accept/check closure if any field is invalid.''')
edit('src/controller.mjs','this.state.completionAudit=result.audit;this.state.review=result.review;', 'if(this.reliableEvidence)rememberAssessments(this.state,answer);\n        this.state.completionAudit=result.audit;this.state.review=result.review;')
edit('src/controller.mjs',"(e.frame_ids.at(-1)===this.state.current||this.hldCritic&&this.state.transientFrames.some(f=>f.evidence_id===e.id&&this.state.supplied.critic.frame_ids.includes(f.id)))&&e.executed&&e.complete&&e.action&&e.id&&\n            (!this.hldCritic||(e.action.inspection===true&&\n              this.state.transitions.find(t=>t.id===e.id)?.receipt.status!=='failure'))", "this.reliableEvidence?validObservation(this.state,e.id):\n            (e.frame_ids.at(-1)===this.state.current||this.hldCritic&&this.state.transientFrames.some(f=>f.evidence_id===e.id&&this.state.supplied.critic.frame_ids.includes(f.id)))&&e.executed&&e.complete&&e.action&&e.id&&\n            (!this.hldCritic||(e.action.inspection===true&&\n              this.state.transitions.find(t=>t.id===e.id)?.receipt.status!=='failure'))")
edit('src/controller.mjs','  recover(kind,reason) {', '''  proposedAnswer(value) {
    check(this.reliableEvidence,'objective answer channel disabled');
    check(value===null||typeof value==='object'&&!Array.isArray(value),'answer must be an object');
    if(value!==null) {
      check(['RETRIEVE','NAVIGATE','MUTATE'].includes(value.task_type),'unsupported answer task_type');
      check(typeof value.status==='string'&&Object.hasOwn(value,'retrieved_data'),'invalid answer schema');
      check(JSON.stringify(value).length<=20000,'answer too long');
    }
    const clean=value===null?null:{task_type:value.task_type,status:value.status,retrieved_data:clone(value.retrieved_data)};
    if(JSON.stringify(clean)!==JSON.stringify(this.state.proposedAnswer??null)) {
      this.state.proposedAnswer=clean;this.state.answerRevision=(this.state.answerRevision??0)+1;
      this.state.review=null;this.state.completionAudit=null;
      if(this.verification.state.phase==='verified')this.verification.state.phase='verifying';
    }
    return {revision:this.state.answerRevision??0};
  }
  recover(kind,reason) {''')
edit('src/controller.mjs','inspectionAction=false,objectiveCommand=null','inspectionAction=false,objectiveCommand=null,readOnly=false')
edit('src/controller.mjs','if(this.hldCritic)action.inspection=inspectionAction===true;', 'if(this.hldCritic)action.inspection=inspectionAction===true;\n    if(this.reliableEvidence)action.read_only=readOnly===true;')
edit('src/rpc.mjs',"else if(request.op==='completion_candidate')", "else if(request.op==='proposed_answer')result=controller.proposedAnswer(request.value);\n      else if(request.op==='completion_candidate')")
edit('src/critic-evidence.mjs',"inspection:t.action?.inspection===true,points:", "inspection:t.action?.inspection===true,read_only:t.action?.read_only===true,points:")
edit('src/hld-critic.mjs',"import {digest}","import {validObservation,supportsFrame,frameIsFresh} from './evidence-router.mjs';\nimport {digest}")
edit('src/hld-critic.mjs',"operation:last?.action.arguments.command??null,receipt:last?.receipt.status??null", "operation:last?.action.arguments.command??null,receipt:last?.receipt.status??null,\n    answerRevision:state.answerRevision??0,requestedEvidence:state.requestedEvidence??[]")
edit('src/hld-critic.mjs',"if(a.status==='met') {", "if(a.status==='met') {\n      if(state.reliableEvidence&&a.id==='G0'&&a.basis==='goal_coverage') {\n        check(known.length>1&&answer.assessments.filter(x=>x.id!=='G0').length===known.length-1&&answer.assessments.filter(x=>x.id!=='G0').every(x=>x.status==='met'),'overall coverage has unresolved goals');\n        check(audit.decision==='supported'&&audit.unverified.length===0,'overall coverage needs independent original-task audit');\n        continue;\n      }")
edit('src/hld-critic.mjs',"if(historical)check(a.frame_ids.some(id=>state.transientFrames?.some(f=>f.id===id&&a.evidence_ids?.includes(f.evidence_id))),", "if(historical)check(a.frame_ids.some(id=>state.reliableEvidence?a.evidence_ids?.some(e=>supportsFrame(state,e,id)):state.transientFrames?.some(f=>f.id===id&&a.evidence_ids?.includes(f.evidence_id))),")
edit('src/hld-critic.mjs',"else check(a.basis==='visible_result'&&a.frame_ids.includes(state.current),'met needs current visible result');", '''else if(state.reliableEvidence&&a.basis==='answer') {
        check(state.proposedAnswer&&state.proposedAnswer.status==='SUCCESS'&&a.answer_revision===state.answerRevision,'answer absent, unsuccessful or stale');
        check(a.frame_ids.length>0&&a.frame_ids.some(id=>a.evidence_ids?.some(e=>supportsFrame(state,e,id))),'answer needs actual source screenshot');
      } else if(state.reliableEvidence) {
        check(a.basis==='visible_result'&&a.frame_ids.some(id=>frameIsFresh(state,id)&&a.evidence_ids?.some(e=>supportsFrame(state,e,id))),'met needs fresh linked visible result');
      } else check(a.basis==='visible_result'&&a.frame_ids.includes(state.current),'met needs current visible result');''')
edit('src/hld-critic.mjs',"state.evidence[id].action.inspection===true),", "(state.reliableEvidence?validObservation(state,id):state.evidence[id].action.inspection===true)),")
edit('python/runtime.py','"plannerContract":config.get("planner_contract",False),','"plannerContract":config.get("planner_contract",False),\n            "reliableEvidence":config.get("reliable_evidence",False),')
for f in (P/'config').glob('*.json'):
 c=json.loads(f.read_text(encoding='utf-8'))
 if 'hld_critic' in c:
  c['reliable_evidence']=True;f.write_text(json.dumps(c,indent=2),encoding='utf-8')
