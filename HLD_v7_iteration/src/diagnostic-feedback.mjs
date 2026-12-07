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
function scratchRecipe(call) {
  const {command,...options}=call.arguments??{};
  if(call.name!=='bash'||options.run_in_background||typeof command!=='string')return null;
  const [head,...lines]=command.split('\n');
  const generated=head.match(/^(?:cd [./\w-]+\s*&&\s*)?cat\s+>\s*([./\w-]*?[A-Za-z_-])(\d+)(\.[A-Za-z]\w*)\s+<<['"]?(\w+)['"]?\s*$/u);
  if(!generated)return null;
  const [,prefix,serial,ext,delimiter]=generated;
  const end=lines.indexOf(delimiter);
  if(end<1)return null;
  const tail=lines.slice(end+1).join('\n'), stem=prefix+serial, source=stem+ext;
  const binary=tail.match(/(?:^|\s)-o\s+([./\w-]+)/u)?.[1];
  if(binary!==stem || !tail.split(/\s+/u).includes(source))return null;
  // Observe only a build followed by the generated executable and stream readers.
  // Additional output files, deployment steps and shell substitutions may be the deliverable.
  const stages=tail.replace(/ 2>&1(?=\s|$)/gu,'').split(/\s*(?:&&|\||;)\s*/u);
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
  const rename=token=>token===source?prefix+'#'+ext:token===binary?prefix+'#':token==='./'+binary?'./'+prefix+'#':token;
  const commandParts=[head.replace(source,prefix+'#'+ext),lines.slice(0,end).join('\n'),
    tail.replace(/[./\w-]+/gu,rename)];
  return {key:digest([commandParts,options]),product:source};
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
  const prior=state.scratchProbe;
  const same=prior?.key===key && !prior.products?.includes(product) && state.observed-prior.step<=6 && row.exitCode===prior.exit &&
    prior.stdout===row.rawHashes.stdout && prior.stderr===row.rawHashes.stderr &&
    (prior.scope?.startsWith('sha256:')?row.before===prior.scope:state.observed-prior.step===1);
  const ids=[...(same?prior.ids:[]),row.id].slice(-3);
  const count=same?prior.count+1:1;
  state.scratchProbe={key,step:state.observed,scope:row.after,count,ids,products:[...(same?prior.products??[]:[]),product].slice(-3),exit:row.exitCode,
    stdout:row.rawHashes.stdout,stderr:row.rawHashes.stderr,route:row.semanticRoute??null};
  if(count>=3) {
    row.repeatedScratchProbe={count,receipts:ids};
    if(count===3)task.planner.queue('repeated_observation_loop',ids);
  }
}

export function scratchFollowup(task,call,scope) {
  const state=task.state, probe=state.scratchProbe;
  if(!probe||probe.count<3||state.observed-probe.step>6)return null;
  const recipe=scratchRecipe(call);
  if(probe.key!==recipe?.key || probe.products?.includes(recipe.product) ||
      (probe.scope?.startsWith('sha256:')?probe.scope!==scope:state.observed!==probe.step))return null;
  const active=task.planner.active(), route=active?.id??null;
  const previous=state.scratchPrompt;
  if(previous?.key===probe.key && (previous.last===probe.ids.at(-1) ||
      previous.route===route && probe.count>=previous.count && probe.count-previous.count<8))return null;
  state.scratchPrompt={key:probe.key,count:probe.count,route,last:probe.ids.at(-1)};
  return {allowed:false,executed:false,reason:'repeated_scratch_probe',receipts:probe.ids,
    equal_results:probe.count,previous_route:probe.route,active_route:route,
    next_planned_step:active?.steps?.[0]?.slice(0,220),progress_signal:active?.progress_signal?.slice(0,220),
    instruction:'The same generated program and shell recipe gave the same exit status and streams under new output names. Check the actual public target against its expected result. If you intentionally need a fresh run, submit it again to execute.'};
}
