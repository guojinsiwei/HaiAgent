import { digest, stable } from './policy.mjs';
import {posix} from 'node:path';

// Receipts describe completed executions. Matching streams do not establish that a
// command is pure or that a service has stopped changing.
export function matchedForegroundReceipt(prior,row) {
  if(!prior || row.tool!=='bash' || prior.tool!=='bash' || !row.before?.startsWith('sha256:') ||
      row.before!==row.after || prior.before!==row.before || prior.after!==row.after ||
      ![row,prior].every(r=>r.executed && r.complete && !r.nativeToolError && !r.jobStage &&
        r.exitCode===0 && !r.arguments?.run_in_background && !/^kz-(?:critic|rollback)-/u.test(r.callId)) ||
      !row.rawHashes?.stdout || !row.rawHashes.stderr || row.rawHashes.stdout!==prior.rawHashes?.stdout ||
      row.rawHashes.stderr!==prior.rawHashes.stderr || !prior.arguments || !row.arguments)return null;
  // Description labels are displayed to the operator and are not shell arguments.
  const {description:currentLabel,...current}=row.arguments, {description:priorLabel,...previous}=prior.arguments;
  if(stable(current)!==stable(previous))return null;
  return {first:prior.identicalReceipt?.first??prior.id,count:(prior.identicalReceipt?.count??1)+1};
}

export function repeatedOutputView(match,content) {
  if(!match || match.count<3 || !content?.length || content.some(b=>b.type!=='text'))return;
  const text='Executed again (exit 0). Stdout and stderr match '+match.count+' consecutive runs. Full output: kz_history id='+match.first+
    '. To resolve a remaining question, measure a different property or compare against an independent expectation.';
  if(content.reduce((n,b)=>n+b.text.length,0)>text.length)return [{type:'text',text}];
}

// Only compare the names of scratch products written by the command itself.
// Numeric input names, program text, flags, constant data and aliasing matter.
// This projection is used for feedback only, never as a cache or executable.
// A generated probe sometimes saves its stdout before selecting a numeric slice.
// Keep the selector itself in the recipe. Only its own numbered /tmp file can
// be treated as a fresh scratch name, and only when read back in this command.
function capturedSlice(tail,stem) {
  if(!/^\/tmp\/[\w-]+\d$/u.test(stem))return null;
  const match=tail.match(/^([^\n;&|]+?)\s+&&\s+([/\w.-]+)\s+>\s*([/\w.-]+)(?:\s+2>&1)?\s*;\s*(awk\s+'NR(?:==\d+|>=\d+ && NR<=\d+)'|sed\s+-n\s+'\d+(?:,\d+)?p')\s+([/\w.-]+)(?:\s*\|\s*cut\s+-c\d+-\d+)?$/u);
  if(!match || match[2]!==stem || match[3]!==stem+'.txt' || match[5]!==match[3])return null;
  return {build:match[1],output:match[3]};
}

function scratchRecipe(call) {
  const {command,description,...options}=call.arguments??{};
  if(call.name!=='bash'||options.run_in_background||typeof command!=='string')return null;
  const [head,...lines]=command.split('\n');
  const generated=head.match(/^(?:cd [./\w-]+\s*&&\s*)?cat\s+>\s*([./\w-]*?[A-Za-z_-])(\d+)(\.[A-Za-z]\w*)\s+<<['"]?(\w+)['"]?\s*$/u);
  if(!generated)return null;
  const [,prefix,serial,ext,delimiter]=generated;
  const end=lines.indexOf(delimiter);
  if(end<1)return null;
  const tail=lines.slice(end+1).join('\n'), stem=prefix+serial, source=stem+ext;
  // Compare only scripts generated and immediately run in /tmp. Keep the
  // entire script body and the displayed range in the identity.
  if(ext==='.py' && head.startsWith('cd /tmp && cat > ') && !source.includes('/')) {
    const run=tail.match(/^(python3?) ([\w-]+\.py)( \| sed -n '\d+(?:,\d+)?p')?$/u);
    if(run && run[2]===source) {
      return {key:digest(['temporary_python',prefix,lines.slice(0,end),run[1],run[3]??'',options]),
        product:source,captured:true};
    }
  }
  const binary=tail.match(/(?:^|\s)-o\s+([./\w-]+)/u)?.[1];
  if(binary!==stem || !tail.split(/\s+/u).includes(source))return null;
  // Observe only a build followed by the generated executable and stream readers.
  // Additional output files, deployment steps and shell substitutions may be the deliverable.
  const slice=capturedSlice(tail,stem);
  const stages=slice?[slice.build,stem]:tail.replace(/ 2>&1(?=\s|$)/gu,'').split(/\s*(?:&&|\||;)\s*/u);
  const [build,...rest]=stages;
  const [compiler,...flags]=build.split(/\s+/u);
  if(!['gcc','cc','clang','g++','c++'].includes(compiler) || flags.some((flag,i)=>
      flag!==source && flag!=='-o' && !(flag===stem && flags[i-1]==='-o') &&
      !/^(?:-O[0-3sg]?|-g|-std=[\w+.-]+|-Wall|-Wextra)$/u.test(flag)))return null;
  let ran=false;
  for(const stage of rest) {
    const [program,...args]=stage.trim().split(/\s+/u);
    if(program===stem||program==='./'+stem) {
      if(args.length && !(args.length===2 && args[0]==='<' && /^[./\w-]+$/u.test(args[1])))return null;
      ran=true;
    } else if(!/^(?:(?:head|tail) -\d+|wc -l|printf '[^']*'|echo ["']?[\w=-]*\$\?["']?)$/u.test(stage))return null;
  }
  if(!ran)return null;
  const scratchStem=slice?'/tmp/#':prefix+'#';
  const rename=token=>token===source?scratchStem+ext:token===binary?scratchStem:token==='./'+binary?'./'+scratchStem:token;
  const commandParts=[head.replace(source,scratchStem+ext),lines.slice(0,end).join('\n'),
    tail.replace(/[./\w-]+/gu,token=>token===slice?.output?scratchStem+'.txt':rename(token))];
  return {key:digest([commandParts,options]),product:source,captured:!!slice};
}

export function observeDiagnostics(task,call,row) {
  if(!row.complete||!row.executed||row.nativeToolError||row.jobStage||!Number.isInteger(row.exitCode)||/^kz-(?:critic|rollback)-/u.test(call.callId))return;
  const state=task.state;
  if(row.runtimeProbe) {
    const prior=state.runtimeWitness;
    const workdir=posix.resolve(task.config?.workspace??'/',call.arguments.workdir??'.',...(row.runtimeProbeDirectories??[]));
    const matches=prior?.probe===row.runtimeProbe && prior.workdir===workdir && state.observed-prior.step<=6;
    if(row.reportedDiagnostic) {
      const same=matches && prior.diagnostic===row.reportedDiagnostic;
      const ids=[...(same?prior.ids:[]),row.id].slice(-3), count=same?(prior.count??0)+1:1;
      state.runtimeWitness={probe:row.runtimeProbe,workdir,diagnostic:row.reportedDiagnostic,ids,count,step:state.observed};
      if(count===3)task.planner.queue('repeated_runtime_diagnostic',ids);
    } else if(matches && row.exitCode===0)delete state.runtimeWitness;
  }
  const recipe=scratchRecipe(call);
  if(!recipe)return;
  const {key,product}=recipe;
  const recent=state.scratchRecent??(state.scratchProbe?[state.scratchProbe]:[]);
  const prior=recent.find(probe=>probe.key===key);
  const same=prior?.key===key && !prior.products?.includes(product) && state.observed-prior.step<=6 && row.exitCode===prior.exit &&
    prior.stdout===row.rawHashes.stdout && prior.stderr===row.rawHashes.stderr &&
    (prior.scope?.startsWith('sha256:')?row.before===prior.scope:state.observed-prior.step===1);
  const ids=[...(same?prior.ids:[]),row.id].slice(-3);
  const count=same?prior.count+1:1;
  state.scratchProbe={key,step:state.observed,scope:row.after,count,ids,products:[...(same?prior.products??[]:[]),product].slice(-3),exit:row.exitCode,
    stdout:row.rawHashes.stdout,stderr:row.rawHashes.stderr,route:row.semanticRoute??null,
    prompt:same?prior.prompt:null};
  // Keep distinct slices separate even when a solver cycles among a few of them.
  state.scratchRecent=[...recent.filter(probe=>probe.key!==key),state.scratchProbe].slice(-6);
  if(count>=3) {
    row.repeatedScratchProbe={count,receipts:ids};
    if(count===3)task.planner.queue('repeated_observation_loop',ids);
  }
}

export function scratchFollowup(task,call,scope) {
  const state=task.state;
  if(!state.scratchProbe)return null;
  const recipe=scratchRecipe(call);
  const probe=(state.scratchRecent??[state.scratchProbe]).find(item=>item.key===recipe?.key);
  if(!probe||probe.count<3||state.observed-probe.step>6)return null;
  if(probe.key!==recipe?.key || probe.products?.includes(recipe.product) ||
      (probe.scope?.startsWith('sha256:')?probe.scope!==scope:state.observed!==probe.step))return null;
  const active=task.planner.active(), route=active?.id??null;
  // Alternating confirmed slices or changing planner routes must not turn a
  // reminder into a stream of rejected tools. Count native observations.
  if(recipe.captured && state.observed-(state.lastSliceHint??-Infinity)<12)return null;
  const previous=probe.prompt??state.scratchPrompt;
  if(previous?.key===probe.key && (previous.last===probe.ids.at(-1) ||
      previous.route===route && probe.count>=previous.count && probe.count-previous.count<8))return null;
  state.scratchPrompt={key:probe.key,count:probe.count,route,last:probe.ids.at(-1)};
  if(recipe.captured)state.lastSliceHint=state.observed;
  probe.prompt=state.scratchPrompt;
  return {allowed:false,executed:false,reason:'repeated_scratch_probe',receipts:probe.ids,
    equal_results:probe.count,previous_route:probe.route,active_route:route,
    next_planned_step:active?.steps?.[0]?.slice(0,220),progress_signal:active?.progress_signal?.slice(0,220),
    instruction:'These native runs produced identical sampled output after renaming scratch files. Use their receipts. Run the public end-to-end check on the current deliverable, compare its result to the requirement, then change the implementation or inspect an independent source if a discrepancy remains. If a fresh run is intentional, submit it again to execute.'};
}

// After submission a reviewer may ask for another probe. Its output can
// legitimately vary with external state, so keep every native receipt.
export function repeatedReviewProbe(state,call,scope) {
  if(!state.critic?.rounds || call.name!=='bash' || call.arguments?.run_in_background ||
      typeof call.arguments?.command!=='string' || !scope?.startsWith('sha256:'))return null;
  const end=state.evidenceNext-1;
  if(end<6 || end-(state.lastReviewProbeHint??-Infinity)<12)return null;
  const {description,...args}=call.arguments;
  const argumentKey=stable(args), receipts=[];
  for(let i=end-5;i<=end;i++) {
    const row=state.evidence['E'+i];
    if(!row?.arguments || row.tool!=='bash' || !row.executed || !row.complete ||
        row.nativeToolError || row.jobStage || row.exitCode!==0 ||
        row.before!==scope || row.after!==scope || /^kz-(?:critic|rollback)-/u.test(row.callId))return null;
    const {description:label,...observed}=row.arguments;
    if(stable(observed)!==argumentKey)return null;
    receipts.push(row.id);
  }
  state.lastReviewProbeHint=end;
  return {allowed:false,executed:false,reason:'repeated_review_probe',receipts,
    instruction:'You already ran this exact probe six times on the same workspace revision. Outputs can differ. Inspect those receipts and identify the public requirement still at risk. Test a different prediction or correct a demonstrated defect. If the deliverable is ready, submit it. If another identical measurement is needed, repeat this call to run it.'};
}
