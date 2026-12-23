// Inference and validation use only the published numerical model.
// Ties resolve to the earliest centroid in the frozen training order.
function require12(ok, name) {
  if (!ok) throw Error('Invalid R12 '+name);
}
function validProgram(steps) {
  if (!Array.isArray(steps) || steps.length>7 || steps.some(x=>typeof x!=='string')) return false;
  if (!steps.length) return true;
  let i=0;
  const prep=new Set();
  while (['challenge','recall','decompose'].includes(steps[i])) {
    if (prep.has(steps[i])) return false;
    prep.add(steps[i++]);
  }
  if (steps[i]==='deepen') {
    if (!(prep.has('challenge')||prep.has('decompose'))) return false;
    i++;
  } else {
    if (steps[i++]!=='propose') return false;
    if (steps[i]==='compare') i++;
    if (!['choose','switch'].includes(steps[i++])) return false;
  }
  if (!['execute_2','execute_4','execute_6'].includes(steps[i++])) return false;
  if (steps[i]==='reassess') i++;
  return i===steps.length;
}

export function buildSelector(model, names) {
  const keys=new Set(names), ids=new Set();
  const vector=v=>v && typeof v==='object' && !Array.isArray(v) &&
    Object.entries(v).every(([k,x])=>keys.has(k)&&Number.isFinite(x));
  const threshold=x=>Number.isFinite(x)&&x>=0&&x<=1;
  require12(threshold(model.min_similarity),'threshold');
  require12(vector(model.weights) && Object.values(model.weights).every(n=>n>=0),'weights');
  const weights=Object.entries(model.weights).filter(([,w])=>w>0);
  require12(weights.length>0 && Array.isArray(model.clusters),'schema');
  const dot=(a,b)=>weights.reduce((v,[k,w])=>v+w*(a[k]??0)*(b[k]??0),0);
  const entries=model.clusters.map(c=>{
    require12((Number.isSafeInteger(c.id)||typeof c.id==='string'&&/^[a-zA-Z0-9_.-]{1,80}$/.test(c.id)) &&
        !ids.has(String(c.id)),'cluster id');
    ids.add(String(c.id));
    const phase=c.phase??'route';
    require12(['opening','route'].includes(phase),'cluster phase');
    const minimum=c.min_similarity??model.min_similarity;
    require12(threshold(minimum)&&vector(c.center)&&validProgram(c.steps),'cluster');
    const norm=dot(c.center,c.center);
    require12(Number.isFinite(norm)&&norm>0,'zero centroid');
    return {id:c.id,phase,center:c.center,norm,minimum,steps:Object.freeze(c.steps.slice())};
  });
  return (features,phase='route')=>{
    require12(['opening','route'].includes(phase),'observation phase');
    require12(vector(features),'observation');
    const norm=dot(features,features);
    if (!(norm>0&&Number.isFinite(norm))) return {reason:'no_signal'};
    let best=-Infinity, winner;
    for (const c of entries) {
      if (c.phase!==phase) continue;
      const v=dot(c.center,features)/Math.sqrt(c.norm*norm);
      if (v>best) {best=v; winner=c;}
    }
    if (!winner) return {reason:'no_clusters'};
    const {id,minimum,steps}=winner;
    const score=Math.max(-1,Math.min(1,best));
    const reason=score<minimum?'below_threshold':!steps.length?'continue':'match';
    return {id,score,minimum,reason,...(reason==='match'?{steps}:{})};
  };
}
