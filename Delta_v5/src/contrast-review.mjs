import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {commandIdentity} from './policy.mjs';
import {readTaskInstruction} from './task-instruction.mjs';
import {clip} from './terminal.mjs';

export const CONTRAST_PROTOCOL = [
  'When contrast_required is true, or a plausible alternative survives the current tests, attach contrast to the relevant check BEFORE execution. Use a public input which separates correct behavior from that alternative. Do not manufacture a new requirement.',
  'checks[i].contrast = {"scenario":"one specific input and the competing interpretation","expected":"exact output line","alternative":"different output line for the same input"}. Use an actual observed result computed by the program, not a fixed marker, a pass count, an echo, or prose. Prefer an existing small regression.',
  'For a Python regression instead, include in contrast: "test_file":"relative/path.py","test_name":"test_name","assertion":"exact single assertion line from that test". expected must be an exact distinctive value or expression in the assertion, alternative a different value. Select this test directly with pytest path.py::test_name, or a named test with -v. Do not give competing inputs identical values.',
  'If the distinguishing observation is unavailable, request ONE minimal test or implementation change via next_step. Do not keep asking for a missing platform, file or environment. When a check is unavailable, switch to an available public interface or a portable fixture. In verdict use only validated observations. An unresolved alternative precludes acceptance.'
].join('\n');

export const repairTask=()=>['sweverified','swepro'].includes(process.env.EVO_DOMAIN);
const run=promisify(execFile);

// Git is queried only inside a repair workspace. Do not invoke the shell,
// external diffs, pagers or fsmonitor. A missing repository is unknown.
export async function patchState(root){
  try{
    const git=async args=>(await run('git',['--no-pager','--no-optional-locks','-c','core.fsmonitor=false',
      '-c','core.hooksPath=/dev/null',...args],{cwd:root,timeout:4000,maxBuffer:1024*1024,windowsHide:true})).stdout;
    if((await git(['rev-parse','--show-prefix'])).trim())return null;
    const names=(await git(['diff','--no-ext-diff','--no-textconv','--name-only','-z','HEAD','--'])+
      await git(['ls-files','--others','--exclude-standard','-z'])).split('\0').filter(Boolean);
    const source=names.filter(n=>!/(^|\/)(?:tests?|specs?|__pycache__|\.pytest_cache)\/|(?:^|\/)test_[^/]+|[._](?:test|spec)\.|\.pyc$|^EVO_TASK\.md$/i.test(n));
    return {files:names.length,implementation:source.length};
  }catch{return null;}
}
export function patchWarning(initial,current){
  if(!initial||!current||initial.implementation||current.implementation)return null;
  return 'No implementation change is visible in the repository. If the task requires a fix, make the smallest source change now and test it. A reproduction or an unsupported platform alone cannot deliver that fix. Do not make a cosmetic edit.';
}

const text=v=>typeof v==='string'&&v.trim().length>0;
const refusal=/\b(?:does not|cannot|can't|doesn't|fails? to|not sufficient to)\s+(?:establish|distinguish|resolve|verify|demonstrate|cover|test|rule out)\b|\b(?:identical|same)\s+(?:inputs|values)\s+(?:mask|hide)\b/i;
export function contrastNeeded(check){
  return refusal.test([check.arguments?.description,check.provenance?.independence,check.provenance?.derivation].join(' '));
}
const plain=s=>text(s)&&s.length<=220&&!/[\r\n]/.test(s);
const generic=/^(?:[0-9]+ (?:tests? )?passed.*|all tests? passed|ok|pass(?:ed)?|success|done|exact-match|exit(?: code)?\s*[=:]?\s*0)$/i;
const executable=(args)=>commandIdentity(args?.command??'');

// A test quotation must be anchored in the selected function, never in a
// different test in the same file. Check the file both before and after review.
export async function testAnchor(root,check){
  const c=check.contrast;
  if(!c?.test_file)return null;
  if(![undefined,'.',root].includes(check.arguments?.workdir))return null;
  if(!plain(c.test_file)||!plain(c.assertion)||!/^test_\w+$/.test(c.test_name??''))return null;
  try{
    const doc=await readTaskInstruction(root,c.test_file,1024*1024);
    const lines=doc.text.split(/\r?\n/);
    const header=new RegExp('^(\\s*)(?:async\\s+)?def\\s+'+c.test_name+'\\s*\\(');
    const at=lines.findIndex(l=>header.test(l));
    if(at<0||lines.slice(at+1).some(l=>header.test(l)))return null;
    const indent=lines[at].match(header)[1].length;
    const literal=c.assertion.trim();
    if(!/^assert\s+|^self\.assert\w+\(/.test(literal)||!literal.includes(c.expected)||literal.includes(c.alternative))return null;
    for(const line of lines.slice(at+1)){
      if(!line.trim()||line.trimStart().startsWith('#'))continue;
      if(line.length-line.trimStart().length<=indent)break;
      if(line.trim()===literal)return doc.sha256;
    }
  }catch{}
  return null;
}
export function assessContrast(check,receipt,before,after){
  const c=check.contrast;
  const result=(status,reason)=>({status,reason,evidence_id:receipt?.evidence_id??null});
  if(contrastNeeded(check))return result('insufficient','The check itself states that it cannot distinguish the alternatives.');
  if(!c)return result('missing','Specify a separating input and the two predicted results before testing.');
  if(!text(c.scenario)||!plain(c.expected)||!plain(c.alternative)||c.expected.trim()===c.alternative.trim()||
     generic.test(c.expected.trim())||generic.test(c.alternative.trim()))
    return result('insufficient','Use distinct predictions on the same input. A generic test summary cannot distinguish them.');
  if(!receipt?.check_available||!receipt.observation_complete||!receipt.execution_identity?.exact_command||
     !receipt.evidence_id||receipt.basis?.level!=='attributed_correctness_basis')
    return result('unavailable','The check needs an available, attributable receipt from the current workspace.');
  const output=String(receipt.stdout??'');
  const [kind,cmd,args]=executable(check.arguments);
  if(kind!=='literal')return result('insufficient','Use a direct public test invocation.');
  if(c.test_file){
    const runner=/^(?:pytest|py\.test)$/.test(cmd.split('/').at(-1))||
      (/^python[\d.]*$/.test(cmd.split('/').at(-1))&&args[0]==='-m'&&args[1]==='pytest');
    const target=args.find(a=>a.split('::')[0].replace(/^\.\//,'')===c.test_file);
    const exact=target?.split('::').at(-1)===c.test_name;
    const named=output.split('\n').some(l=>l.includes(c.test_file+'::')&&l.split('::').at(-1).split(/[\s[]/)[0]===c.test_name&&/\bPASSED\b/.test(l));
    if(!runner||!before||before!==after||!target||(!named&&!(exact&&/\b[1-9]\d* passed\b/.test(output))))
      return result('insufficient','Run the selected regression with a stable assertion in the named test and a visible passing result.');
  }else{
    if(/^(?:echo|printf|cat|grep|rg|head|tail|sed|awk|true|ls)$/.test(cmd.split('/').at(-1))||
       args.includes('-c')||args.includes('-e'))return result('insufficient','Check a computed result instead of printing or reading back a marker.');
    const lines=output.split('\n').map(s=>s.trim());
    const wanted=lines.includes(c.expected.trim()),other=lines.includes(c.alternative.trim());
    if(other&&!wanted)return result('alternative','The observed line matches the competing prediction. Inspect the implementation.');
    if(!wanted||other)return result('insufficient','The output does not uniquely distinguish these predictions. Isolate the observation.');
  }
  if(!receipt.passed)return result('unavailable','The execution did not provide a passing current receipt.');
  return result('supported','A current observation supports the registered distinction.');
}

export function assessPlan(checks,receipts,anchors,required){
  const probes=[];
  for(const [i,c] of checks.entries()){
    if(!c.contrast&&!contrastNeeded(c))continue;
    probes.push({index:i,...assessContrast(c,receipts[i],anchors[i]?.before,anchors[i]?.after)});
  }
  const issue=probes.find(p=>p.status!=='supported');
  const ok=!issue&&(!required||!!probes.length);
  const next=issue?.reason??'No concrete distinction was exercised.';
  const scenario=issue&&checks[issue.index].contrast?.scenario;
  return {required,ok,probes,...(ok?{}:{next_step:clip(next+' '+(text(scenario)?scenario:'')+
    ' Check one real input for which two plausible implementations differ. Keep the inputs distinct. Reuse an existing result if it already settles this.',550)})};
}
