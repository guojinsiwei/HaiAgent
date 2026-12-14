import {windowSignals} from './window-signals.mjs';
import {repeatedPages} from './route-inspection-cycle.mjs';

// Only bounded numerical context is evolvable. No prompts, code, task names,
// model, verifier, budget or command permissions can be encoded as actions.
export const FEATURES=Object.freeze({windowReads:12,windowFailures:12,history:1,repeats:12,pages:12,failures:12,reinspections:12,inspections:12,
  edits:12,checks:12,progress:1,refuted:1,alternatives:12,actions:24,periodic:1,baselineReview:1,priorSwitches:12});
export const ACTIONS=Object.freeze(['continue','review','compare','revisit','contrast']);

// The same strategic choice can reuse a viable challenger or generate one.
export function resolveAction(action,x) {
  return action==='contrast'?(x.alternatives?'revisit':'compare'):action;
}
export const seedPolicy=()=>parsePolicy({version:8,stallThreshold:3,rules:[]});

function shape(obj,names) {
  if(!obj || typeof obj!=='object' || Array.isArray(obj) ||
      Object.keys(obj).sort().join(',')!==names || Object.keys(obj).some(k=>k.includes(',')))
    throw Error('Unexpected fields in evolution policy');
}
function valid(k,v) {
  return typeof k==='string' && Object.hasOwn(FEATURES,k) && Number.isSafeInteger(v) && v>=0 && v<=FEATURES[k];
}
export function parsePolicy(value) {
  shape(value,'rules,stallThreshold,version');
  if(value.version!==8 || value.stallThreshold!==3 || !Array.isArray(value.rules) || value.rules.length>8)
    throw Error('Expected a bounded v8 exploration policy');
  const rules=Array.from(value.rules,rule=>{
    shape(rule,'action,when');
    if(!ACTIONS.includes(rule.action) || !Array.isArray(rule.when) || !rule.when.length || rule.when.length>3)
      throw Error('Invalid exploration rule');
    const used=new Set();
    const when=Array.from(rule.when,c=>{
      shape(c,'feature,op,value');
      if(!valid(c.feature,c.value) || used.has(c.feature) || !['gte','lte'].includes(c.op))
        throw Error('Invalid exploration predicate');
      used.add(c.feature);
      return Object.freeze({...c});
    });
    if(!when.some(c=>c.feature==='history' && c.value===(c.op==='gte'?1:0)))
      throw Error('Rule must specify one observation channel');
    return Object.freeze({when:Object.freeze(when),action:rule.action});
  });
  return Object.freeze({version:8,stallThreshold:3,rules:Object.freeze(rules)});
}

export function featuresFor({history=null,actions=0,window=12,rows=[],signal={},alternatives=0,priorSwitches=0}={}) {
  const facts={
    ...windowSignals(rows,actions>=window && signal.action==='review' && !history),
    history:Number(Boolean(history)),repeats:history?.repeats??0,pages:history?.pages.length??0,
    failures:signal.stallCount??0,
    reinspections:repeatedPages(rows,2)?.redundant??0,
    inspections:rows.filter(r=>['read','grep','glob'].includes(r.tool) || r.category==='read').length,
    edits:rows.filter(r=>r.before?.startsWith('sha256:') && r.after?.startsWith('sha256:') && r.before!==r.after).length,
    checks:rows.filter(r=>['build','test'].includes(r.category) || r.reviewChecks?.length).length,
    progress:Number(Boolean(signal.recentImprovement || signal.publicCheckPassed ||
      signal.routeCondition?.field==='progress_signal')),
    refuted:Number(signal.routeCondition?.field==='abandon_when'),
    alternatives,actions,periodic:Number(actions>=window),baselineReview:Number(signal.action==='review'),priorSwitches
  };
  for (const k of Object.keys(facts)) facts[k]=Math.min(FEATURES[k],facts[k]);
  return facts;
}

export function decide(policy,features) {
  if(Object.keys(features).length!==Object.keys(FEATURES).length ||
    !Object.keys(FEATURES).every(k=>valid(k,features[k]))) throw Error('Invalid exploration context');
  const fallback={action:features.baselineReview?'review':'continue',ruleIndex:-1};
  if (features.progress && !features.baselineReview) return fallback;
  for (const [ruleIndex,{when,action}] of policy.rules.entries()) {
    if(!when.every(({feature:k,op,value:n})=>op==='gte'?features[k]>=n:features[k]<=n))continue;
    if(action==='revisit' && !features.alternatives)continue;
    if((features.refuted || features.progress) && (action==='contrast' || action==='revisit' || action==='compare'))return fallback;
    if(action==='continue' && features.baselineReview && (!features.periodic || features.refuted))return fallback;
    return {action:resolveAction(action,features),ruleIndex};
  }
  return fallback;
}
