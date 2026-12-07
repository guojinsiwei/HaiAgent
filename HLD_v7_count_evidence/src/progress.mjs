import { relativeTarget } from './memory.mjs';
import { artifactTarget } from './artifacts.mjs';
import { reviewInstructionLines } from './public-contract.mjs';

function knownFormatPaths(goal,root) {
  const paths=new Set();let section=false;
  function add(raw) {
    try {
      const p=root?artifactTarget(root,raw):relativeTarget(raw.replace(/^\/app\//,''));
      if(!/^(?:tests|solution|logs\/verifier|\.git)\//u.test(p))paths.add(p);
    } catch{} // Paths outside the declared artifact roots are not delivery targets.
  }
  const lines=goal.split('\n');
  for(let i=0;i<lines.length;i++) {
    const raw=lines[i];
    const line=raw.trim(),heading=line.replace(/^#+/,'').trim();
    if(/required\s+(output|artifacts?|files?)|deliverables?|outputs?\s+required|交付物|需要(?:的)?(?:输出|交付)/i.test(heading)){section=true;}
    else if(section&&(line.startsWith('#')||heading.endsWith(':')&&!/^[-*+]/.test(line)))section=false;
    const cue=/\b(?:generate|create|produce|write|save|deliver|must\s+include|put\s+it\s+in\s+(?:a|the)\s+file\s+(?:called|named))\b|输出|生成|创建|保存|交付/iu.exec(line);
    if(!cue&&!section)continue;
    if(/\b(?:optionally|optional|for example|for instance|e\.g\.|if desired|if needed)\b|^\s*(?:example|sample)\s*:/iu.test(line))continue;
    let text=cue?line.slice(cue.index+cue[0].length).trim():line;
    if(cue && /\b(?:to|into|at|as|in)$/iu.test(text) && /^\s*[\x60"']?(?:\/|\.\/|[\w-]+\.[\w-]+)/u.test(lines[i+1]??''))
      text+=' '+lines[++i].trim();
    const boundary=/\s+(?:from|using|based on|with (?:the )?input|after (?:reading|loading)|and (?:read|use|load))\b/iu;
    // Explicit destination operands take precedence over the source operand
    // (e.g. "Write the contents of input.tsv to /app/output.query").
    const dest=/\b(?:to|into|at|as|in)\s+(?:(?:the\s+)?file\s+)?(?=[\x60"']?(?:[./\w-]+\/|[\w-]+\.))/iu.exec(text);
    let operand=(dest?text.slice(dest.index+dest[0].length):text).split(boundary)[0];
    operand=operand.replace(/^(?:(?:me|both)\s+|(?:an?|the)\s+(?:[\w+#-]+\s+)?(?:program|script|file)\s+(?:(?:named|called)\s+)?)/iu,'');
    // Accept arbitrary extensions only for an explicitly named destination.
    // Keep ordinary prose on the known-format path matcher below.
    const literal=/^(?:([\x60"'])([\w./ -]+)\1|((?:[.\w/-]+\/)?[\w-]+(?:\.[\w-]+)+))(?=$|[\s,;:.])/u;
    let match=literal.exec(operand);
    if(match) {
      while(match) {
        const name=match[2]??match[3];
        if(name.includes('/')||/\.\w+$/u.test(name))add(name);
        const separator=/^\s*(?:,\s*(?:and\s+)?|and\s+)/iu.exec(operand.slice(match[0].length));
        if(!separator)break;
        operand=operand.slice(match[0].length+separator[0].length);
        match=literal.exec(operand);
      }
      continue;
    }
    for(const m of operand.matchAll(/(?<![\w.\/-])(?:\/|\.\/)?(?:[\w.-]+\/)*[\w.-]+\.(?:jsonl?|csv|tsv|md|txt|py|sh|ya?ml|toml|xml|html|pdf|png|np[yz]|parquet)(?![\w.-])/g)) {
      add(m[0]);
    }
  }
  return [...paths].slice(0,24);
}
// Resolve ordinary sentence punctuation and explicit multi-line output lists
// for both the running progress panel and the final submission.
const negation=/\b(?:not(?! only\b)|never|without|avoid|exclude[ds]?|excluding|except|forbidden|prohibited|omit|no|don't|mustn't)\b|禁止|不要|不得|无需/iu;
function affirmativeText(text) {
  // A format qualifier can sit between the value and its destination. Remove
  // just that modifier; keep all prohibitions on actions and paths intact.
  text=text.replace(/\bwithout\s+(?:spaces?|commas?|whitespace|quotes?|newlines?)(?:\s*(?:,|and\b|or\b)\s*(?:spaces?|commas?|whitespace|quotes?|newlines?))*(?:\s*\(e\.g\.\s*["'\d., +-]+\))?\s+(?=(?:to|into|in)\s+(?:the\s+)?(?:file\b|[./]))/giu,' ');
  const clauses=text.split(/(?<=[.!?。！？])\s+|[;；]|,?\s+\b(?:but|instead)\s+|,?\s+\band\s+(?=(?:do\b|never\b|create\b|write\b|save\b|produce\b|generate\b))/iu);
  return clauses.map(clause=>{
    const at=clause.search(negation);
    if(at<0)return clause;
    // Preserve an affirmative action before a subordinate prohibition. A noun
    // preceding "must not exist" is not itself an affirmative action.
    const prefix=clause.slice(0,at);
    return /\b(?:generate|create|produce|write|save|deliver)\b|生成|创建|保存|交付/iu.test(prefix)?prefix:'';
  }).filter(Boolean).join('\n');
}
export function deliveryPaths(task,root=null) {
  const lines=[],listedPaths=new Set();
  // A task consisting entirely of one mandatory artifact specification also
  // declares its output. Inside a longer task the same wording can describe
  // an input precondition, so delivery there still needs a destination cue.
  const soleCsv=/^\s*[`"']?((?:\.?\/|\/)?(?:[\w-]+\/)*[\w-]+\.csv)[`"']?\s+(?:must|shall)\s+contain\s+(?:exactly\s+)?(?:\d+|[a-z]+)\s+(?:(?:unique|distinct)\s+)?[a-z]+\.?\s*$/iu.exec(task);
  if(soleCsv)listedPaths.add(soleCsv[1]);
  let outputList=false,excludedList=false;
  for(const line of reviewInstructionLines(task,{listedPaths})) {
    const item=/^\s*(?:[-*+]|\d+[.)])\s/.test(line);
    if(line.trim() && !item){outputList=false;excludedList=false;}
    const positive=affirmativeText(line);
    if(!positive && negation.test(line) && /[:：]\s*$/.test(line)) {
      excludedList=true;
      lines.push('#'); // end an earlier "Required outputs" section
    }
    if(excludedList)continue;
    const named=positive.match(/^(?:please\s+)?(?:write|create|deliver|produce)\s+(?:me\s+)?(?:a\s+single|one)\s+(?:source\s+)?file\s+(?:in|at|named|called)\s+[`"']?((?:[./\w-]+\/)?[\w-]+(?:\.[\w-]+)+)(?=[`"',\s.:;]|$)/iu);
    if(named)listedPaths.add(named[1]);
    if(positive)lines.push((outputList?'Save ':'')+positive.replace(/\.(?=\s|$)/g,''));
    if(/\b(?:write|save|output|produce)\b.*\b(?:files?|paths?|as|to)\s*:\s*$/i.test(positive))outputList=true;
  }
  const paths=new Set(knownFormatPaths(lines.join('\n'),root));
  for(const raw of listedPaths) {
    try {
      const key=root?artifactTarget(root,raw):relativeTarget(raw.replace(/^\/app\//u,''));
      if(!/^(?:tests|solution|logs\/verifier|\.git)\//u.test(key))paths.add(key);
    }catch{} // Explicit lists use the same configured artifact roots.
  }
  return [...paths];
}

export function progressView(state,config,dependencies,root=null) {
  const requested=deliveryPaths(state.taskGoal,root);
  state.delivery={requested_artifacts:requested,missing:requested.filter(p=>dependencies[p]==='missing'),unverified:requested.filter(p=>!dependencies[p]||dependencies[p]==='unknown'),
    correctness:'unverified; path existence and zero exit are not task completion'};
  if(config.budgetDisabled===true){
    state.budgetView={requests:state.usage.requests,tools:state.usage.tools,maxRequests:null,maxTools:null,phase:'unlimited',
      instruction:'No request, tool or monetary cap. The separately configured server wall-time deadline still applies; never assume unlimited time. Continue useful work and verify delivery.',
      server_wall_seconds:config.serverWallSeconds??null,cost_guard:'disabled'};
    return;
  }
  const ratios=[state.usage.requests/(config.maxRequests??800),state.usage.tools/(config.maxTools??600)];
  if(config.wallSeconds)ratios.push((Date.now()-state.startedAt)/(config.wallSeconds*1000));
  const ratio=Math.max(...ratios);
  state.budgetView={requests:state.usage.requests,tools:state.usage.tools,maxRequests:config.maxRequests??800,maxTools:config.maxTools??600,
    phase:ratio>=.85?'delivery_priority':ratio>=.6?'consolidate':'ordinary',
    instruction:ratio>=.85?'Prioritize public verification and preserve a usable partial delivery; no extra budget.':ratio>=.6?'Consolidate working changes, inspect remaining requirements, avoid open-ended exploration.':'Continue evidence-driven work.',
    cost_guard:config.costPolicy?'enabled_conservative_reservation':'not_configured'};
  if(ratio>=.6 && state.delivery.missing.length)
    state.delivery.next_step='Create the missing requested deliverables with the best-supported implementation, then exercise them through the public interface before refining secondary diagnostics.';
}
