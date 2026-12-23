// A voluntary submission can race a still-improving candidate. Link live DSH
// observations by job ID and detached shell observations by their redirected log.
// No command is executed here, and reported progress never certifies a result.
const usable=r=>r.tool==='bash' && r.executed===true && !r.nativeToolError && !r.aborted && !r.timedOut;
const output=r=>[r.stdout,r.stderr].map(s=>String(s??'').slice(-4096)).join('\n');
const seq=r=>Number(r.id.slice(1));
const ended=text=>/\b(?:fatal|killed|terminated|cancelled|aborted|no such process|done|finished|completed|failed|succeeded|exit (?:code|status))\b|\b(?:candidate|artifact|output)\s+(?:is\s+)?(?:ready\b|bytes\s*[:=]\s*[1-9])/iu.test(text);

function progress(text) {
  const samples=text.matchAll(/(?:\bprogress\s*[:=]?\s*|\[\s*|(?:^|\s)(?=\d+(?:\.\d+)?%\|))(\d{1,3}(?:\.\d+)?)\s*%/giu);
  let last;
  for(const sample of samples)last=Number(sample[1]);
  return last;
}

function pendingArtifact(row) {
  const body=output(row);
  return !ended(body)&&/\b(?:not (?:yet )?ready|still (?:running|pending))\b|(?:\bbytes\s*[:=]\s*|\/[\w./-]+\s+)0\s*$|^0(?:\s+\/[\w./-]+)?\s*$/imu.test(body);
}

function detachedLaunch(r) {
  if(!usable(r)||!r.complete||r.exitCode!==0||r.jobStage&&r.jobStage!=='final')return null;
  const cmd=r.command??'';
  if(!/(?:^|\s)&(?:\s|$)/u.test(cmd)||!/(?:\bnohup\b|\bsetsid\b|\$!)/u.test(cmd))return null;
  // Only literal paths. An unbound process name or an arbitrary progress
  // string in a file is insufficient to justify steering the solver.
  const paths=[...cmd.matchAll(/>{1,2}\s*['"]?([./\w-]+)(?=['"\s;&]|$)/gu)]
    .map(m=>m[1]).filter(name=>name!=='/dev/null');
  return paths.at(-1);
}

function watch(rows,activeJobs) {
  const running=new Set(activeJobs.filter(j=>!j.finalized&&j.status==='running').map(j=>j.id));
  const logs=new Map(), jobs=new Map();
  for(const r of rows) {
    if(r.checkStatus==='public_check_passed'||r.taskSuccess===true) {
      logs.clear();jobs.clear();continue;
    }
    if(r.jobId && (r.jobStage==='final'||(r.jobStatus && r.jobStatus!=='running')))jobs.delete(r.jobId);
    if(!usable(r))continue;
    const launch=detachedLaunch(r);
    if(launch) {
      logs.set(launch,{launch:r.id,channel:'detached'});
      continue;
    }
    let job;
    if(r.jobId&&r.jobStage!=='final') {
      if(!running.has(r.jobId)||r.jobStatus&&r.jobStatus!=='running')continue;
      if(!jobs.has(r.jobId))jobs.set(r.jobId,{launch:r.launchEvidence??r.id,channel:'native'});
      job=jobs.get(r.jobId);
    } else if(logs.size&&r.complete) {
      const paths=new Set((r.command??'').match(/[./\w-]+/gu));
      const linked=[...logs].filter(([file])=>paths.has(file));
      if(linked.length===1)job=linked[0][1];
    }
    if(!job)continue;
    const body=output(r);
    if(ended(body)) {
      job.ended=true;continue;
    }
    if(r.exitCode>0)continue;
    const percent=progress(body);
    if(percent===undefined)continue;
    if(percent>=100)job.ended=true;
    job.advancing=percent>job.percent;
    job.percent=percent;job.row=r;
  }
  return [...logs.values(),...jobs.values()].filter(j=>!j.ended&&j.row)
    .sort((a,b)=>seq(b.row)-seq(a.row));
}

export function pendingWork(state,activeJobs=[]) {
  const previous=state.completionWaits??[];
  if(state.completion?.status==='completed_publicly')return null;
  const rows=Object.values(state.evidence??{}).sort((a,b)=>seq(a)-seq(b)).slice(-64);
  for(const {launch,channel,row,percent,advancing} of watch(rows,activeJobs)) {
    // Only the most recent observation or a directly following not-ready
    // check. A later completed validation retires the old progress signal.
    const last=rows.at(-1);
    if(row!==last && (rows.at(-2)!==row||!usable(last)||!last.complete||!pendingArtifact(last)))continue;
    const prior=previous.find(w=>w.launch===launch);
    // One new, inconclusive poll may bridge a plateau. Neither a repeated
    // final answer nor a flat sequence can renew this allowance.
    const grace=prior && !prior.grace && prior.percent===percent && seq(last)>prior.observed;
    if(!grace && (!advancing || (prior && Math.floor(percent)<=Math.floor(prior.percent))))continue;
    const notice={reason:'background_progress',channel,launch,evidenceId:row.id,percent,
      grace:!!grace,observed:seq(last)};
    state.completionWaits=[...previous.filter(w=>w.launch!==launch).slice(-63),notice];
    return notice;
  }
  return null;
}
