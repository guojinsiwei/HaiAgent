import {anchors, labeledSteps} from './demand.mjs';
import {createFilter, families, modes, makePolicy, checked, project} from './filter.mjs';
import {wireRow} from './wire.mjs';

function missed(visible, demand) {
  return [...demand].filter(word => !visible.has(word));
}

// Build policy-independent training statistics; the renderer never receives
// nextText, demand labels, official scores, or the host name as input features.
export function profileRun(run, measure = text => Buffer.byteLength(text)) {
  const strict = labeledSteps(run.steps), broad = labeledSteps(run.steps,{includeSeen:true});
  let index = 0;
  const rows = [];
  const adapter = createFilter({host:run.host, onView({context}) {
    const id = context.view.id;
    const newUse = strict[index].get(id), anyUse = broad[index].get(id);
    const fixed = anchors(context.view.stdout + '\n' + context.view.stderr);
    const variants = {}, prices = new Map();
    for (const mode of modes) {
      const body = project(mode,context);
      const seen = anchors(body.stdout + '\n' + body.stderr);
      const missingNew = missed(seen,newUse), missingAny = missed(seen,anyUse);
      const encoded = JSON.stringify(wireRow(context.view,body));
      if (!prices.has(encoded)) {
        const price = measure(encoded);
        if (!(Number.isFinite(price) && price > 0)) throw new Error('Expected positive display cost');
        prices.set(encoded,price);
      }
      variants[mode] = {cost:prices.get(encoded), newHits:newUse.size-missingNew.length,
        anyHits:anyUse.size-missingAny.length,
        lostNew:missingNew.filter(w => fixed.has(w)).length, lostAny:missingAny.filter(w => fixed.has(w)).length};
    }
    rows.push({kind:context.kind, newUse:newUse.size, anyUse:anyUse.size, variants});
  }});
  for (const step of run.steps) { adapter.observe(step.receipts); index++; }
  return {host:run.host,taskId:run.taskId,rows};
}

function select(rowsByTask) {
  const support = rowsByTask.filter(rows => rows.some(row => row.variants.full.anyHits > 0)).length;
  if (support < 2) return 'fold';
  let best = 'full', bestRatio = 1, bestGains = 0;
  for (const mode of modes.filter(m => m !== 'full')) {
    if (rowsByTask.some(rows => rows.some(r => r.variants[mode].lostAny || r.variants[mode].lostNew))) continue;
    const ratios = rowsByTask.filter(rows => rows.length).map(rows =>
      rows.reduce((n,r) => n+r.variants[mode].cost,0) / rows.reduce((n,r) => n+r.variants.full.cost,0));
    const ratio = ratios.reduce((a,b) => a+b,0)/ratios.length;
    const gains = rowsByTask.filter(rows => rows.some(r=>r.variants[mode].anyHits > r.variants.full.anyHits)).length;
    if (mode.includes('+') && (gains < 2 || ratio > 1.08)) continue;
    if (gains > bestGains || gains === bestGains && ratio < bestRatio && (gains || ratio <= 0.99)) {
      best=mode; bestRatio=ratio; bestGains=gains;
    }
  }
  return best;
}

export function fitProfiles(host, profiles, parent=null) {
  if (!profiles.length || profiles.some(p => p.host !== host)) throw new Error('Training requires same-host runs');
  if (parent) {
    parent = checked(parent);
    if (parent.stage !== 'active' || parent.host !== host) throw new Error('Invalid active parent');
  }
  const used = new Set([...(parent?.trainedOn ?? []),...(parent?.validatedOn ?? [])]);
  for (const p of profiles) {
    if (used.has(p.taskId)) throw new Error('Duplicate training task or prior split overlap');
    used.add(p.taskId);
  }
  const rules = {};
  for (const kind of families) {
    const groups = profiles.map(p => p.rows.filter(r => r.kind === kind));
    rules[kind] = groups.some(rows => rows.length) ? select(groups) : parent?.rules[kind] ?? 'fold';
  }
  return makePolicy(host,rules,[...(parent?.trainedOn ?? []),...profiles.map(p=>p.taskId)],
    {parent:parent?.id ?? null,validatedOn:parent?.validatedOn ?? []});
}

export function learnPolicy(host, runs, parent=null, measure) {
  return fitProfiles(host,runs.map(run => profileRun(run,measure)),parent);
}

// This gate certifies replay metrics only. Deployment is an explicit act by
// the host, with a separate call to createFilter; learning never hot-swaps it.
export function assessPolicy(candidate, runs, parent=null, measure=text=>Buffer.byteLength(text)) {
  candidate = checked(candidate);
  if (parent) parent = checked(parent);
  if (candidate.stage !== 'candidate' || candidate.parent !== (parent?.id ?? null) ||
      parent && (parent.stage !== 'active' || parent.host !== candidate.host)) throw new Error('Parent mismatch');
  if (parent && (parent.trainedOn.some(id => !candidate.trainedOn.includes(id)) ||
      parent.validatedOn.some(id => !candidate.validatedOn.includes(id)))) throw new Error('Missing parent task lineage');
  const known = new Set([...candidate.trainedOn,...candidate.validatedOn]);
  const fold = makePolicy(candidate.host,Object.fromEntries(families.map(k=>[k,'fold'])),[]);
  const controls = {full:null,fold,...(parent ? {parent} : {})};
  const comparisons = Object.fromEntries(Object.keys(controls).map(name=>[name,{cost:0,lost:0,gainTasks:0}]));
  let supportedTasks=0, beforeBytes=0, afterBytes=0, after=0;
  function price(text) {
    const value=measure(text);
    if (!Number.isFinite(value) || value<0 || (text.length && !value)) throw new Error('Invalid validation cost');
    return value;
  }
  for (const run of runs) {
    if (run.host !== candidate.host || known.has(run.taskId)) throw new Error('Invalid validation host or overlap');
    known.add(run.taskId);
    const uses=labeledSteps(run.steps,{includeSeen:true});
    const gained=new Set();
    let supported=false;
    const views={};
    const arms={...controls,trial:candidate};
    const filters=Object.fromEntries(Object.entries(arms).map(([arm,policy])=>[arm,
      createFilter({host:run.host,policy,trial:true,taskId:run.taskId,
        onView({context,rendered}) { views[arm].set(context.view.id,anchors(rendered.stdout+'\n'+rendered.stderr)); }})]));
    for (const [i,step] of run.steps.entries()) {
      for (const [arm,filter] of Object.entries(filters)) {
        views[arm]=new Map();
        const text=filter.observe(step.receipts);
        if (arm==='trial') { after+=price(text); afterBytes+=Buffer.byteLength(text); }
        else comparisons[arm].cost+=price(text);
        if (arm===(parent?'parent':'full')) beforeBytes+=Buffer.byteLength(text);
      }
      for (const [id,words] of uses[i]) for (const word of words) {
        const seen=views.trial.get(id).has(word);
        for (const [name,comparison] of Object.entries(comparisons)) {
          if (views[name].get(id).has(word)) {
            supported=true;
            if (!seen) comparison.lost++;
          } else if (seen) gained.add(name);
        }
      }
    }
    if (supported) supportedTasks++;
    for (const name of gained) comparisons[name].gainTasks++;
  }
  const acceptable=c=>c.lost===0 && (after<c.cost || (c.gainTasks>=2 && after<=1.08*c.cost));
  const accepted=supportedTasks>=2 && Object.values(comparisons).every(acceptable);
  return {accepted,supportedTasks,lost:Math.max(...Object.values(comparisons).map(c=>c.lost)),comparisons,
    candidateCost:after,baselineBytes:beforeBytes,candidateBytes:afterBytes,
    active:accepted ? makePolicy(candidate.host,candidate.rules,candidate.trainedOn,
      {stage:'active',parent:candidate.parent,validatedOn:[...candidate.validatedOn,...runs.map(r=>r.taskId)]}) : null};
}
