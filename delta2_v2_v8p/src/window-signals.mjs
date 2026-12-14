// Shared representation for the live planner and the anonymized prefix
// replay. Keys represent identical observations within this window only.
export function packWindow(rows) {
  const seen=new Map();
  return rows.map(r=>{
    const known=[r.before,r.after].every(s=>s?.startsWith('sha256:'));
    const interrupted=r.aborted || r.timedOut || (r.jobStage && r.jobStage!=='final');
    const valid=r.executed && r.complete && !r.nativeToolError && !interrupted;
    const edit=known && r.before!==r.after;
    const read=valid && known && !edit && (r.category==='read' || ['read','grep','glob'].includes(r.tool));
    let key=0;
    if(read && !r.displayPartial && r.stdout) {
      const target=r.observedTargets?.length?r.observedTargets:r.key;
      const sig=JSON.stringify([target,r.stdout,r.stderr,r.after]);
      if(!seen.has(sig))seen.set(sig,seen.size+1);
      key=seen.get(sig);
    }
    return [valid,edit,r.failureObserved || r.nativeToolError || r.exitCode>0,read,
      ['build','test'].includes(r.category),key,r.checkStatus==='public_check_passed',known,interrupted]
      .map((v,i)=>i===5?v:Number(!!v));
  });
}

export function summarizeWindow(x) {
  const out={windowReads:0,windowFailures:0};
  if(!x.length || x.some(r=>r[1] || r[6] || r[8]) ||
      x.filter(r=>r[0]).length*2<x.length)return out;
  const seen=new Set();
  for(const [valid,,failed,read,,key] of x) {
    if(!valid)continue;
    if(failed)out.windowFailures++;
    if(read && key) {
      if(seen.has(key))out.windowReads++;
      seen.add(key);
    }
  }
  return out;
}

export function windowSignals(rows,due) {
  return summarizeWindow(due?packWindow(rows):[]);
}
