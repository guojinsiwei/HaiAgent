// Data-only conditional programs for memory presentation and role handoffs.
// These programs run before model input construction. They cannot invoke tools,
// edit facts, change role schedules or alter acceptance/permission gates.
import {words} from '../frozen-hld-v8/src/policy.mjs';
const object=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const exact=(x,keys)=>object(x)&&Object.keys(x).sort().join(',')===[...keys].sort().join(',');
const check=(ok,message)=>{if(!ok)throw Error('runtime policy: '+message);};
const CONTEXT_TYPES={role:'string',stage:'string',app:'string',surface:'string',error:'string',has_pending_recovery:'boolean',verification_pending:'boolean'};
const RECORD_TYPES={same_frame:'boolean',same_route:'boolean',disputed:'boolean',pinned:'boolean',query_overlap:'number',age_steps:'number',source_role:'string',decision:'string',category:'string',text:'string'};
function expression(value,prefix,depth=0,budget={nodes:0},target=null) {
  check(object(value)&&depth<=4&&++budget.nodes<=64,'bounded expression required');
  for(const key of ['all','any'])if(Object.hasOwn(value,key)) {
    check(exact(value,[key])&&Array.isArray(value[key])&&value[key].length<=8,'invalid logical expression');
    return {[key]:value[key].map(v=>expression(v,prefix,depth+1,budget,target))};
  }
  if(Object.hasOwn(value,'not')) {
    check(exact(value,['not']),'invalid not expression');
    return {not:expression(value.not,prefix,depth+1,budget,target)};
  }
  check(exact(value,['field','op','value'])&&typeof value.field==='string','invalid predicate');
  const [scope,field,...rest]=value.field.split('.'),types=prefix==='context'?CONTEXT_TYPES:RECORD_TYPES;
  check(scope===prefix&&!rest.length&&Object.hasOwn(types,field),'unknown predicate field');
  // Native memory and structured-context records have no reliable step field.
  // Age predicates are supported only for handoffs created with a recorded step.
  check(field!=='age_steps'||target==='handoff','age_steps is supported only for handoffs');
  const type=types[field];check(typeof value.value===type,'predicate value type mismatch');
  check(['eq',...(type==='string'?['contains']:[]),...(type==='number'?['gte','lte']:[])].includes(value.op),'unsupported predicate operator');
  if(type==='string')check(value.value.length<=160&&(value.op!=='contains'||value.value.trim().length>0),'invalid predicate text');
  if(type==='number')check(Number.isSafeInteger(value.value)&&value.value>=0&&value.value<=100000,'invalid predicate number');
  return {field:value.field,op:value.op,value:value.value};
}
export function validateRuntimePolicy(input) {
  if(input==null)return null;
  check(exact(input,['schema_version','rules'])&&input.schema_version===1&&Array.isArray(input.rules)&&input.rules.length<=24,'invalid program');
  const ids=new Set();
  const rules=input.rules.map(row=>{
    check(exact(row,['id','target','when','select','effect'])&&typeof row.id==='string'&&/^[a-z][a-z0-9_-]{0,47}$/.test(row.id)&&!ids.has(row.id),'invalid rule identity');
    ids.add(row.id);check(['memory','information','handoff'].includes(row.target),'unknown rule target');
    const e=row.effect;
    check(object(e)&&Object.keys(e).length>0&&Object.keys(e).every(k=>['priority','protect','omit'].includes(k)),'invalid effect');
    if(Object.hasOwn(e,'priority'))check(Number.isSafeInteger(e.priority)&&Math.abs(e.priority)<=10,'invalid priority');
    if(Object.hasOwn(e,'protect'))check(e.protect===true&&row.target==='information','only information may be protected');
    if(Object.hasOwn(e,'omit'))check(e.omit===true&&row.target==='handoff','only stale handoffs may be omitted');
    return {id:row.id,target:row.target,when:expression(row.when,'context'),
      select:expression(row.select,'record',0,{nodes:0},row.target),effect:{...e}};
  });
  return {schema_version:1,rules};
}
export const validateExecutionPolicy=validateRuntimePolicy;
function matches(expr,env) {
  if(expr.all)return expr.all.every(x=>matches(x,env));
  if(expr.any)return expr.any.some(x=>matches(x,env));
  if(expr.not)return !matches(expr.not,env);
  const [scope,field]=expr.field.split('.'),actual=env[scope]?.[field];
  if(typeof actual!==typeof expr.value)return false;
  if(expr.op==='eq')return actual===expr.value;
  if(expr.op==='contains')return actual.normalize('NFKC').toLowerCase().includes(expr.value.normalize('NFKC').toLowerCase());
  return expr.op==='gte'?actual>=expr.value:actual<=expr.value;
}
export function runtimePolicyContext(controller,role,stage=null) {
  const s=controller.state,semantic=controller.semantic?.state.current;
  const events=s.events??[];
  const errors=Object.entries(s.activeRoleErrors??{}).filter(([errorRole,e])=>{
    if(e.step!==s.step||typeof e.reason!=='string'||(e.frame_id!=null&&e.frame_id!==s.current)||
       (e.route_id!=null&&e.route_id!==controller.planner?.state.active))return false;
    const index=events.findLastIndex(row=>row.type==='role_unavailable'&&row.role===errorRole&&row.step===e.step&&row.reason===e.reason);
    return !events.some((row,i)=>(row.step>e.step||row.step===e.step&&(index<0||i>index))&&
      ((['semantic_route_selected','semantic_route_switch_proposed'].includes(row.type)&&row.from!==row.to)||
       (row.type==='role_applied'&&row.role===errorRole)));
  });
  return {role,stage:stage??'',app:semantic?.frame_id===s.current?semantic.app??'':'',
    surface:semantic?.frame_id===s.current?semantic.surface??'':'',
    error:errors.map(([r,e])=>`${r}: ${e.reason}`).join(' ').slice(0,2000),
    has_pending_recovery:(s.recoveryItems??[]).some(x=>x.status==='pending'),
    verification_pending:controller.verification?.state.phase==='verifying'&&
      controller.verification.state.checks.some(x=>x.status==='pending')};
}
// records and archives are never mutated. Higher priorities are retained first:
// memories pack from the front; information/handoffs pack from the back.
export function applyRuntimePolicy(input,{target,context,records,query='',current_frame=null,route_id=null,pinned_ids=[],evidence={},step=0,category=''}) {
  const policy=validateRuntimePolicy(input),pins=new Set(pinned_ids),terms=words(query);
  const rules=(policy?.rules??[]).filter(r=>r.target===target&&matches(r.when,{context}));
  const rows=records.map((row,index)=>{
    const refs=(row.evidence_ids??[]).map(id=>evidence[id]).filter(Boolean);
    const text=[row.text,row.condition,row.conclusion,row.operation,row.next_step,row.reason,row.handoff].filter(x=>typeof x==='string').join(' ');
    const sameFrame=current_frame!=null&&(row.frame_id===current_frame||refs.some(e=>e.after===current_frame||e.frame_ids?.at(-1)===current_frame));
    const sameRoute=route_id!=null&&(row.route_id===route_id||refs.some(e=>e.semanticRoute===route_id));
    const disputed=!!row.disputed||/disputed|conflict/.test(row.status??'');
    const pinned=pins.has(row.id)||(row.evidence_ids??[]).some(id=>pins.has(id));
    const eventStep=Number.isSafeInteger(row.step)?row.step:null;
    const record={same_frame:sameFrame,same_route:sameRoute,disputed,pinned,
      query_overlap:[...words(text)].filter(w=>terms.has(w)).length,age_steps:eventStep==null?0:Math.max(0,step-eventStep),
      source_role:row.role??row.source??'',decision:row.decision??'',category,text};
    const applied=rules.filter(r=>matches(r.select,{record}));
    const stale=(typeof row.frame_id==='string'&&current_frame!=null&&row.frame_id!==current_frame)||
      (typeof row.route_id==='string'&&route_id!=null&&row.route_id!==route_id);
    // Current claims and explicitly disputed/pinned claims cannot be dropped by a learned rule.
    const omit=target==='handoff'&&stale&&!sameFrame&&!disputed&&!pinned&&row.decision!=='recheck'&&applied.some(r=>r.effect.omit);
    return {row:structuredClone(row),index,priority:applied.reduce((n,r)=>n+(r.effect.priority??0),0),
      protected:target==='information'&&(sameFrame||disputed||pinned||applied.some(r=>r.effect.protect)),
      fixed:target==='memory'&&(pinned||disputed||sameFrame),omit,applied:applied.map(r=>r.id)};
  });
  const matched=rows.some(r=>r.applied.length);
  let result=rows;
  if(matched) {
    const movable=rows.filter(r=>!r.fixed&&!r.omit).sort((a,b)=>(target==='memory'?b.priority-a.priority:a.priority-b.priority)||a.index-b.index);
    let n=0;result=target==='memory'?rows.map(r=>r.fixed?r:movable[n++]):movable;
  }
  const kept=result.map(r=>r.row),key=r=>r.id??r.handoff_id??JSON.stringify(r);
  return {records:kept,protected_keys:matched?result.filter(r=>r.protected).map(r=>JSON.stringify(r.row)):[],
    protected_ids:matched?result.filter(r=>r.fixed).map(r=>r.row.id):[],
    decision:{target,category,matched_rules:[...new Set(rows.flatMap(r=>r.applied))],
      before:records.map(key),after:kept.map(key),omitted:rows.filter(r=>r.omit).map(r=>key(r.row)),
      changed:JSON.stringify(records)!==JSON.stringify(kept),
      protected_count:matched?result.filter(r=>r.protected).length:0}};
}
