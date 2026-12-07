// Task-local presentation policy. Monitor/action associations are retrieval hints,
// never memory truth, causal benefit, execution confirmation or task success.
import {createHash} from 'node:crypto';
const copy=structuredClone;
const object=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const exact=(x,keys)=>object(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));
const check=(ok,message)=>{if(!ok)throw Error('context evolution: '+message);};
const mid=x=>typeof x==='string'&&/^M[1-9]\d*$/.test(x);
const eid=x=>typeof x==='string'&&/^E[1-9]\d*$/.test(x);
export const recordKey=x=>JSON.stringify(x);
export const CONTEXT_FIELDS=['facts','unresolved_issues','incomplete_plans','analysis_and_conclusions'];
const fingerprint=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex');
export function validateContextEvolution(config) {
  if(config===null||config===undefined)return null;
  check(object(config)&&Object.keys(config).every(k=>['schema_version','mode','min_samples'].includes(k)), 'unknown configuration field');
  const value={schema_version:config.schema_version,mode:config.mode??'shadow',min_samples:config.min_samples??2};
  check(value.schema_version===1&&['shadow','enforce'].includes(value.mode)&&value.min_samples===2,'unsupported policy configuration');
  return value;
}
function profile(history) {
  if(history.length<2)return 0;
  const balance=history.reduce((n,x)=>n+(x.outcome==='effective'?1:-1),0);
  return balance>=2?1:balance<=-2?-1:0;
}
export class ContextEvolution {
  constructor(taskId,config,saved=null) {
    check(typeof taskId==='string'&&taskId.trim(),'task identity required');
    this.config=validateContextEvolution(config);check(this.config,'enabled configuration required');
    if(saved!==null) {
      check(exact(saved,['schema_version','task_id','config','revision','seen','memories','updates'])&&saved.schema_version===1&&saved.task_id===taskId,'incompatible or cross-task checkpoint');
      check(JSON.stringify(validateContextEvolution(saved.config))===JSON.stringify(this.config),'checkpoint configuration mismatch');
      check(Number.isSafeInteger(saved.revision)&&saved.revision>=0&&Array.isArray(saved.seen)&&saved.seen.every(eid)&&new Set(saved.seen).size===saved.seen.length&&object(saved.memories)&&Array.isArray(saved.updates),'malformed checkpoint');
      for(const [id,rows] of Object.entries(saved.memories)) {
        check(mid(id)&&Array.isArray(rows)&&rows.length<=8&&rows.length>0&&new Set(rows.map(r=>r.evidence_id)).size===rows.length,'invalid memory history');
        check(rows.every(r=>exact(r,['evidence_id','outcome'])&&saved.seen.includes(r.evidence_id)&&['effective','ineffective'].includes(r.outcome)),'invalid learning observation');
      }
      check(saved.updates.length===saved.revision&&saved.updates.every((u,i)=>exact(u,['revision','evidence_id','outcome','memory_ids','profiles','causal_benefit_proven'])&&u.revision===i+1&&saved.seen[i]===u.evidence_id&&['effective','ineffective'].includes(u.outcome)&&Array.isArray(u.memory_ids)&&u.memory_ids.length>0&&u.memory_ids.every(mid)&&new Set(u.memory_ids).size===u.memory_ids.length&&object(u.profiles)&&Object.keys(u.profiles).length===u.memory_ids.length&&u.memory_ids.every(id=>[-1,0,1].includes(u.profiles[id]))&&u.causal_benefit_proven===false),'invalid revision ledger');
      check(saved.seen.length===saved.updates.length,'invalid observation ledger');
      const replay={};
      for(const u of saved.updates)for(const id of u.memory_ids) {
        replay[id]=[...(replay[id]??[]),{evidence_id:u.evidence_id,outcome:u.outcome}].slice(-8);
        check(profile(replay[id])===u.profiles[id],'revision profile mismatch');
      }
      check(Object.keys(replay).length===Object.keys(saved.memories).length&&Object.entries(replay).every(([id,rows])=>JSON.stringify(rows)===JSON.stringify(saved.memories[id])),'history differs from revision ledger');
      this.state=copy(saved);
    } else this.state={schema_version:1,task_id:taskId,config:copy(this.config),revision:0,seen:[],memories:{},updates:[]};
  }
  snapshot(){return copy(this.state);}
  score(id){return profile(this.state.memories[id]??[]);}
  // Called ONLY at the end of successful production Monitor apply. A rejected
  // answer may leave a native diagnostic event but cannot enter this learner.
  observe(controller,outcome) {
    if(!outcome||!eid(outcome.evidence_id)||this.state.seen.includes(outcome.evidence_id))return null;
    const accepted=controller.state.events.findLast(e=>e.type==='role_applied'&&e.role==='monitor');
    const row=controller.state.evidence[outcome.evidence_id],semantic=outcome.semantic_result;
    if(accepted?.step!==controller.state.step||controller.state.recent.at(-1)!==outcome.evidence_id||
       !row?.executed||!row.complete||!['success','unknown'].includes(row.receipt_status)||
       semantic?.evidence_id!==outcome.evidence_id||!['effective','ineffective'].includes(semantic?.outcome))return null;
    const ids=[...new Set((outcome.memory_use??[]).filter(m=>['apply','justified_retry'].includes(m.decision)&&mid(m.id)&&controller.memory.state.items.some(x=>x.id===m.id)).map(m=>m.id))];
    if(!ids.length)return null;
    for(const id of ids)this.state.memories[id]=[...(this.state.memories[id]??[]),{evidence_id:outcome.evidence_id,outcome:semantic.outcome}].slice(-8);
    this.state.seen.push(outcome.evidence_id);
    const update={revision:++this.state.revision,evidence_id:outcome.evidence_id,outcome:semantic.outcome,memory_ids:ids,
      profiles:Object.fromEntries(ids.map(id=>[id,this.score(id)])),causal_benefit_proven:false};
    this.state.updates.push(update);return copy(update);
  }
  present({role,memories,structured,currentFrame,pinnedIds=[]}) {
    check(['solver','planner'].includes(role),'only managed roles may evolve context');
    const baseline=copy(memories),pins=new Set(pinnedIds);
    // Move whole records only. Pins and disputed memories keep native positions;
    // disputed claims remain visible for recheck and never acquire positive rank.
    const disputed=m=>!!m.disputed||/disputed/.test(m.status??'');
    const fixed=m=>pins.has(m.id)||disputed(m);
    const free=baseline.map((m,index)=>({m,index})).filter(x=>!fixed(x.m))
      .sort((a,b)=>this.score(b.m.id)-this.score(a.m.id)||a.index-b.index).map(x=>x.m);
    let n=0;const ranked=baseline.map(m=>fixed(m)?m:free[n++]);
    const result=copy(structured),protectedStructured={};
    const weightedRefs=new Map();
    for(const m of memories)for(const id of m.evidence_ids??[])weightedRefs.set(id,Math.max(weightedRefs.get(id)??-1,disputed(m)?0:this.score(m.id)));
    const pinnedRefs=new Set(memories.filter(m=>pins.has(m.id)).flatMap(m=>m.evidence_ids??[]));
    const learned=memories.some(m=>!disputed(m)&&this.score(m.id)!==0);
    for(const f of CONTEXT_FIELDS) {
      const rows=result[f]??[];
      // The original GUI view is chronological. Keep current/latest observations
      // as whole records even if mandatory text causes a soft budget overflow.
      const pinKeys=new Set([...rows.slice(-2),...rows.filter(r=>r.frame_id===currentFrame||(r.evidence_ids??[]).some(id=>pinnedRefs.has(id)))].map(recordKey));
      protectedStructured[f]=learned?[...pinKeys]:[];
      if(learned)result[f]=rows.map((r,index)=>({r,index,weight:pinKeys.has(recordKey(r))?2:
        Math.max(-1,...(r.evidence_ids??[]).map(id=>weightedRefs.get(id)??0))}))
        .sort((a,b)=>a.weight-b.weight||a.index-b.index).map(x=>x.r);
    }
    const decision={schema_version:1,mode:this.config.mode,revision:this.state.revision,role,
      baseline_memory_ids:baseline.map(m=>m.id),candidate_memory_ids:ranked.map(m=>m.id),
      memory_profiles:Object.fromEntries(memories.map(m=>[m.id,this.score(m.id)])),
      baseline_structured_sha256:fingerprint(structured),candidate_structured_sha256:fingerprint(result),
      protected_record_counts:Object.fromEntries(Object.entries(protectedStructured).map(([k,v])=>[k,v.length])),
      causal_benefit_proven:false};
    return {memories:this.config.mode==='enforce'?ranked:baseline,
      structured:this.config.mode==='enforce'?result:copy(structured),
      protectedStructured:this.config.mode==='enforce'?protectedStructured:{},decision};
  }
}
