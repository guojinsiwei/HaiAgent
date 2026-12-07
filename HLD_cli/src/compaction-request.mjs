// Keep the upstream compaction engine, journal and metered transport. This
// adapter only adds a bounded summary instruction and remembers known truncation.
const keyFor=o=>JSON.stringify([o.sessionId??'',o.provider??'',o.model??'']);
const BASE='Write a concise continuation checkpoint, target at most 1000 words. Preserve the original task constraints, current deliverable paths, verified facts with evidence IDs, unresolved obligations, failed hypotheses and the next useful action. Do not copy source code, command transcripts, long outputs, repeated route descriptions or earlier summaries verbatim. Reference journal/evidence IDs and file paths for details. Distinguish observations from guesses; do not declare success or erase unresolved requirements.';
const SHORT='The preceding summary reached its output limit and was not committed. Use at most 600 words; consolidate repeated observations and use file/evidence references. Preserve constraints and unresolved obligations. Do not repeat the incomplete summary.';

export function compactionRequest(options,state={},maxCompletionTokens=16384) {
  if(options.purpose!=='compaction')return {options,adjusted:false};
  const previous=state.sessions?.[keyFor(options)],truncated=previous?.truncated===true;
  const limit=Number.isSafeInteger(options.maxTokens)?options.maxTokens:4096;
  const maxTokens=truncated?Math.min(Math.max(limit,8192),maxCompletionTokens):limit;
  const content={type:'text',text:BASE+(truncated?'\n'+SHORT:'')};
  const messages=[...(options.messages??[])];
  if(messages.at(-1)?.role==='user'){
    const last=messages.at(-1),old=Array.isArray(last.content)?last.content:[{type:'text',text:String(last.content??'')}];
    messages[messages.length-1]={...last,content:[...old,content]};
  }else messages.push({role:'user',content:[content]});
  return {options:{...options,messages,maxTokens},adjusted:true,
    receipt:{previous_known_truncation:truncated,maxTokens,instruction_version:1}};
}

// Call only after the normal meter settles a response. An HTTP/stream failure
// or missing usage cannot authorize automatic retry or a larger next request.
export function recordCompactionFinish(state,options,finish,{settled=false}={}) {
  if(options.purpose!=='compaction'||!settled||!['stop','max-tokens'].includes(finish?.kind))return false;
  state.sessions??={};
  const key=keyFor(options);
  state.sessions[key]={truncated:finish.kind==='max-tokens',finish:finish.kind,output_cap:options.maxTokens??null};
  const keys=Object.keys(state.sessions);
  for(const old of keys.slice(0,-64))delete state.sessions[old];
  return true;
}
