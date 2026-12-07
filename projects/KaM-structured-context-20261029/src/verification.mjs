const text=x=>typeof x==='string'&&x.trim().length>0;
const check=(p,m)=>{if(!p)throw new Error(m);};

export class Verification {
  constructor(state=null, adaptive=false) {
    this.adaptive=adaptive;
    this.state=state??{round:0,phase:'solving',checks:[],frame:null,step:-1};
  }
  begin(answer,obligations,frame,step,eligibleEvidence=[]) {
    check(Array.isArray(answer?.checks)&&answer.checks.length>=1&&answer.checks.length<=3,
      'verification needs 1-3 concrete GUI checks');
    const known=new Set(obligations.map(o=>o.id)),covered=new Set();
    for(const row of answer.checks) {
      check(Array.isArray(row.goal_ids)&&row.goal_ids.length>0&&
        new Set(row.goal_ids).size===row.goal_ids.length&&row.goal_ids.every(id=>known.has(id)),
        'verification checks must cite known goal IDs');
      check(text(row.instruction)&&text(row.expected),'verification needs GUI instruction and expected observation');
      check(row.instruction.length<=1200&&row.expected.length<=1200,'verification text too long');
      row.goal_ids.forEach(id=>covered.add(id));
    }
    check(covered.size===known.size,'verification plan must cover every public goal including G0');
    const round=this.state.round+1;
    this.state={round,phase:'verifying',frame,step,checks:answer.checks.map((r,i)=>({
      ...structuredClone(r),original_instruction:r.instruction,id:`K${round}_${i+1}`,
      evidence_ids:this.adaptive?eligibleEvidence.map(e=>e.id):[],status:'pending',
      last_review_step:this.adaptive?-1:step}))};
  }
  active() {return this.state.checks.find(c=>c.status==='pending')??null;}
  observe(id,evidence) {
    if(this.adaptive) {
      if(evidence.receipt.status==='failure')return;
      for(const row of this.state.checks.filter(c=>c.status==='pending'))
        if(!row.evidence_ids.includes(evidence.id))row.evidence_ids.push(evidence.id);
      return;
    }
    const row=this.active();
    if(!row||row.id!==id||evidence.step<=this.state.step||evidence.receipt.status==='failure')return;
    row.evidence_ids.push(evidence.id);
  }
  reviewCheck(value,frame,step) {
    const row=this.active();
    check(row&&value.check_id===row.id,'review must name the active verification check');
    check(['complete','continue','mismatch'].includes(value.decision)&&text(value.reason),'invalid check review');
    check(Array.isArray(value.frame_ids)&&value.frame_ids.includes(frame),'check review needs current screenshot');
    check(Array.isArray(value.evidence_ids)&&value.evidence_ids.length>0&&
      value.evidence_ids.every(id=>row.evidence_ids.includes(id))&&
      (this.adaptive||value.evidence_ids.some(id=>Number(id.slice(1))>row.last_review_step)),
      'check review requires newly executed inspection evidence');
    if(value.decision!=='complete')check(text(value.next_step),'unfinished check needs a concrete next GUI inspection');
    row.last_review_step=step;row.last_review=structuredClone(value);
    if(value.decision==='complete')row.status='observed';
    else if(value.decision==='continue')row.instruction=value.next_step;
    if(this.state.checks.every(c=>c.status==='observed'))this.state.phase='review_ready';
  }
  validateAssessment(value) {
    check(this.state.phase==='review_ready','active GUI verification has not completed');
    check(Array.isArray(value.check_ids)&&value.check_ids.length>0&&
      new Set(value.check_ids).size===value.check_ids.length,'met assessment needs verification check_ids');
    check(Array.isArray(value.evidence_ids)&&value.evidence_ids.length>0,
      'met assessment needs newly executed verification evidence');
    const rows=value.check_ids.map(id=>this.state.checks.find(c=>c.id===id));
    check(rows.every(c=>c&&c.status==='observed'&&c.goal_ids.includes(value.id)),
      'verification check must actually cover the assessed goal');
    const allowed=new Set(rows.flatMap(c=>c.evidence_ids));
    check(value.evidence_ids.every(id=>allowed.has(id)),
      'closure must cite executed evidence from these verification checks');
  }
  finish(accepted,frame) {
    this.state.phase=accepted?'verified':'needs_revision';this.state.verified_frame=accepted?frame:null;
  }
  allows(frame) {return this.state.phase==='verified'&&this.state.verified_frame===frame;}
  view() {return structuredClone({...this.state,active_check:this.active()});}
}
