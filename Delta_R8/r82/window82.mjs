// Reproject one successful source read for the pending route review. The
// evidence store, task, warnings, other observations and stderr stay intact.
const gap = '\n[... omitted ...]\n';
const risk = /\b(?:errors?|warnings?|fail(?:ed|ure)?|exceptions?|traceback|denied|unverified|truncated|missing|not found|incomplete)\b/i;
const words = s => s.match(/[A-Za-z_][A-Za-z_0-9]{2,99}/g) ?? [];
const stop = new Set('the and for are was its with which when this that not has from before after under while their both have than only how each whether inspect check return'.split(' '));

function weights(trial) {
  const scores = new Map();
  for (const field of ['check','support','refute','alternative','locator','witness']) {
    if (typeof trial[field] !== 'string') continue;
    for (const word of words(trial[field])) {
      const token = word.toLowerCase();
      if (stop.has(token)) continue;
      const score = field==='witness'?24:/_|\d|[a-z][A-Z]/.test(word) ? 12 : token.length >= 7 ? 4 : 2;
      scores.set(token, Math.max(score,scores.get(token) ?? 0));
      if (token.endsWith('s') && token.length>5 && !scores.has(token.slice(0,-1)))
        scores.set(token.slice(0,-1),1);
    }
  }
  return scores;
}

function focus(text,shown,trial) {
  const cap = Math.min(1800,shown.length+400);
  if(text.length<=cap)return text;
  const score = weights(trial);
  const lines = text.split('\n'), keep = new Set();
  let peak=-1, best=0;
  for(let i=0;i<lines.length;i++){
    const line=lines[i];
    if(i<3 || i>=lines.length-3 || (risk.test(line) && shown.includes(line)))keep.add(i);
    if(line.length>cap || !/^\s*\d+[:|]/.test(line))continue;
    let value=0;
    const tokens=new Set(words(line.toLowerCase()));
    for(const token of tokens){
      value+=score.get(token)??0;
      if(token.includes('_'))for(const part of token.split('_'))if(score.has(part))value+=2;
      // Preserve visible identifiers such as a conversion helper that
      // contains a requested domain term but has no exact token match.
      if(token.includes('_') && token.length>8 && shown.includes(line) &&
          [...score].some(([term])=>term.length>=7 && token.includes(term)))keep.add(i);
    }
    if(value && /\b(?:if|elif|return|raise|assert)\b/.test(line))value+=3;
    if(value>best){best=value;peak=i;}
  }
  if(peak<0)return shown;
  const render=()=>{
    let prior=-1, result='';
    for(const i of [...keep].sort((a,b)=>a-b)){
      result+=(prior<0?'':prior+1===i?'\n':gap)+lines[i];
      prior=i;
    }
    return result;
  };
  keep.add(peak);
  let result=render();
  if(result.length>cap)return shown;
  // Include surrounding statements in source order. Never compress a missing
  // interval into an apparently contiguous sequence of source lines.
  for(let r=1;r<=48;r++){
    for(const i of [peak+r,peak-r]){
      if(i<0||i>=lines.length||keep.has(i))continue;
      keep.add(i);
      const next=render();
      if(next.length>cap)keep.delete(i);
      else result=next;
    }
  }
  return result;
}

export function focusReview(payload, evidence) {
  const review=payload?.trigger?.r7, id=review?.observation;
  if(payload?.stage!=='route_review' || (payload.role && payload.role!=='semantic_planner') ||
      !/^E[1-9]\d*$/.test(id) || !review.trial)return payload;
  const shown=payload.evidence?.[id], raw=evidence?.[id];
  if(!shown || !raw || shown.id!==id || raw.id!==id || shown.tool!=='read' || raw.tool!=='read' ||
     !shown.complete || !raw.complete || !raw.executed || raw.nativeToolError || shown.nativeToolError ||
     raw.failureObserved || raw.timedOut || raw.aborted || raw.signal || raw.jobStage ||
     raw.before!==shown.before || raw.after!==shown.after || raw.semanticRoute!==shown.semanticRoute ||
     typeof raw.stdout!=='string' || typeof shown.stdout!=='string' ||
     !shown.stdout || raw.stdout.length<=shown.stdout.length || raw.stdout.length>128*1024)return payload;
  const stdout=focus(raw.stdout,shown.stdout,review.trial);
  if(stdout===shown.stdout)return payload;
  return {...payload,evidence:{...payload.evidence,[id]:{...shown,stdout}}};
}
