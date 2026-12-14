import {anchors, labeledSteps} from './demand.mjs';
import {createFilter, families, modes, makePolicy, checked, project} from './filter.mjs';

function missed(visible, demand) {
  return [...demand].filter(word => !visible.has(word));
}

// Build policy-independent training statistics; the renderer never receives
// nextText, demand labels, official scores, or the host name as input features.
export function profileRun(run) {
  const strict = labeledSteps(run.steps), broad = labeledSteps(run.steps,{includeSeen:true});
  let index = 0;
  const rows = [];
  const adapter = createFilter({host:run.host, onView({context}) {
    const id = context.view.id;
    const newUse = strict[index].get(id), anyUse = broad[index].get(id);
    const fixed = anchors(context.view.stdout + '\n' + context.view.stderr);
    const variants = {};
    for (const mode of modes) {
      const body = project(mode,context);
      const seen = anchors(body.stdout + '\n' + body.stderr);
      const missingNew = missed(seen,newUse), missingAny = missed(seen,anyUse);
      variants[mode] = {bytes:Buffer.byteLength(JSON.stringify(body)), newHits:newUse.size-missingNew.length,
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
  if (support < 2) return 'full';
  let best = 'full', bestRatio = 1;
  for (const mode of modes.slice(1)) {
    if (rowsByTask.some(rows => rows.some(r => r.variants[mode].lostAny || r.variants[mode].lostNew))) continue;
    // Give every training task one vote on footprint. A verbose long
    // trajectory cannot select the display for all other tasks by itself.
    const ratios = rowsByTask.filter(rows => rows.length).map(rows =>
      rows.reduce((n,r) => n+r.variants[mode].bytes,0) / rows.reduce((n,r) => n+r.variants.full.bytes,0));
    const ratio = ratios.reduce((a,b) => a+b,0)/ratios.length;
    if (ratio < bestRatio && ratio <= 0.99) { best=mode; bestRatio=ratio; }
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
    rules[kind] = groups.some(rows => rows.length) ? select(groups) : parent?.rules[kind] ?? 'full';
  }
  return makePolicy(host,rules,[...(parent?.trainedOn ?? []),...profiles.map(p=>p.taskId)],
    {parent:parent?.id ?? null,validatedOn:parent?.validatedOn ?? []});
}

export function learnPolicy(host, runs, parent=null) {
  return fitProfiles(host,runs.map(profileRun),parent);
}

// This gate certifies replay metrics only. Deployment is an explicit act by
// the host, with a separate call to createFilter; learning never hot-swaps it.
export function assessPolicy(candidate, runs, parent=null) {
  candidate = checked(candidate);
  if (parent) parent = checked(parent);
  if (candidate.stage !== 'candidate' || candidate.parent !== (parent?.id ?? null) ||
      parent && (parent.stage !== 'active' || parent.host !== candidate.host)) throw new Error('Parent mismatch');
  if (parent && (parent.trainedOn.some(id => !candidate.trainedOn.includes(id)) ||
      parent.validatedOn.some(id => !candidate.validatedOn.includes(id)))) throw new Error('Missing parent task lineage');
  const known = new Set([...candidate.trainedOn,...candidate.validatedOn]);
  let before = 0, after = 0, lost = 0, supportedTasks = 0;
  for (const run of runs) {
    if (run.host !== candidate.host || known.has(run.taskId)) throw new Error('Invalid validation host or overlap');
    known.add(run.taskId);
    const labels = labeledSteps(run.steps,{includeSeen:true});
    let observable = false;
    const oldView = new Map();
    let idx = 0;
    const control = createFilter({host:run.host,policy:parent,taskId:run.taskId,
      onView({context,rendered}) {oldView.set(context.view.id,anchors(rendered.stdout + '\n' + rendered.stderr));}});
    const trial = createFilter({host:run.host,policy:candidate,trial:true,taskId:run.taskId,
      onView({context,rendered}) {
        const seen = anchors(rendered.stdout + '\n' + rendered.stderr);
        for (const key of labels[idx].get(context.view.id)) {
          if (!oldView.get(context.view.id).has(key)) continue;
          observable = true;
          if (!seen.has(key)) lost++;
        }
      }});
    for (const step of run.steps) {
      oldView.clear();
      before += Buffer.byteLength(control.observe(step.receipts));
      after += Buffer.byteLength(trial.observe(step.receipts));
      idx++;
    }
    if (observable) supportedTasks++;
  }
  const accepted = supportedTasks >= 2 && lost === 0 && after < before;
  return {accepted,supportedTasks,lost,baselineBytes:before,candidateBytes:after,
    active:accepted ? makePolicy(candidate.host,candidate.rules,candidate.trainedOn,
      {stage:'active',parent:candidate.parent,validatedOn:[...candidate.validatedOn,...runs.map(r => r.taskId)]}) : null};
}
