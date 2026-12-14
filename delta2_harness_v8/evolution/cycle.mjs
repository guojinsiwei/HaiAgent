// The only promotion path reads the original scored campaign. It has no API key,
// deployment, reward-file writer or untrusted code generation capability.
import assert from 'node:assert/strict';
import {createHash,randomUUID} from 'node:crypto';
import {mkdirSync,readFileSync,readdirSync,renameSync,writeFileSync} from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {seedPolicy,parsePolicy} from '../src/evolved-policy.mjs';
import {digest} from '../src/policy.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';
import {developmentWindows,fitWindows} from './window-fit.mjs';
import {loadWeakFeedback} from '../verification/replay.mjs';
import {pairedTrials} from './trials.mjs';
import {propose} from './induce.mjs';
import {assess,learnFeedback} from './feedback.mjs';

const sha=value=>createHash('sha256').update(value).digest('hex');
const read=file=>JSON.parse(readFileSync(file,'utf8'));
const put=(file,value)=>writeFileSync(file,JSON.stringify(value,null,2)+'\n',{flag:'wx'});
const folder=(root,index)=>path.resolve(root,'round-'+String(index+1).padStart(3,'0'));
function optimizerId(){
  const base=new URL('./',import.meta.url);
  const files=[...readdirSync(base).filter(n=>n.endsWith('.mjs')).sort(),'../verification/replay.mjs'];
  return digest(files.map(n=>[n,sha(readFileSync(new URL(n,base)))]));
}

export function bootstrap() {
  const {tasks,samples,archiveSha256}=loadWeakFeedback();
  const feedback=samples.map(s=>({...s,task:digest(s.task)}));
  const history=propose(seedPolicy(),feedback);
  const windows=fitWindows(history.policy,developmentWindows(tasks));
  return {diagnostic:tasks,archiveSha256,feedback,proposal:{policy:windows.policy,
    edits:[...history.edits,...windows.edits]},windowSource:windows.source};
}

// No policy is modified online. A new round inherits the accepted executable
// rules. Observations outside the preceding two batches expire automatically.
export function nextState(state,pairs) {
  const incumbent=parsePolicy(state.incumbent),candidate=parsePolicy(state.challenger);
  const audit=assess(pairs);
  const retained=audit.promote?candidate:incumbent;
  const fresh=learnFeedback(pairs);
  const updated=new Set(fresh.map(r=>digest(r.features)));
  const feedback=[...fresh,...state.recent.filter(r=>!updated.has(digest(r.features)))];
  const proposal=propose(retained,feedback);
  const tried=[...state.tried,digest([incumbent,candidate])];
  const duplicate=tried.includes(digest([retained,proposal.policy]));
  return {audit,incumbent:retained,generation:state.generation+Number(audit.promote),
    recent:fresh,tried,feedbackHash:digest(feedback),
    challenger:proposal.edits.length && !duplicate?proposal.policy:null,
    edits:proposal.edits,reason:duplicate?'previously_tested':proposal.edits.length?'proposed':'no_supported_edit'};
}

function materialize(state,tasks,holdout,parentSeal,purpose='development') {
  if(!state.challenger || !tasks)return null;
  const policies={incumbent:state.incumbent,challenger:state.challenger};
  const body={policyFamily:'harness-v8',purpose,createdAt:new Date().toISOString(),
    tasks,heldout:holdout,parentId:digest(policies.incumbent),
    candidateId:digest(policies.challenger),policies,generation:state.generation,
    sourceHash:workflowSourceIdentity().sourceHash,optimizerId:optimizerId(),
    parentSeal,feedbackHash:state.feedbackHash,monitorEnabled:false};
  return {...body,studyId:sha(JSON.stringify(body))};
}

// Append by atomically publishing a complete, numbered directory. Simultaneous
// writers cannot overwrite an existing nonempty round or double-apply a batch.
function publish(root,entry){
  const target=folder(root,entry.index),tmp=target+'.'+randomUUID()+'.tmp';
  mkdirSync(tmp);
  put(path.join(tmp,'incumbent.json'),entry.state.incumbent);
  if(entry.study){
    put(path.join(tmp,'challenger.json'),entry.state.challenger);
    put(path.join(tmp,'paired-study.json'),entry.study);
  } else if(digest(entry.state.incumbent)!==digest(seedPolicy())){
    const dir=path.join(tmp,'final');
    const comparison={...entry.state,incumbent:seedPolicy(),challenger:entry.state.incumbent};
    entry.finalStudy=materialize(comparison,entry.holdout,[],entry.parentSeal,'evaluation');
    mkdirSync(dir);
    put(path.join(dir,'incumbent.json'),comparison.incumbent);
    put(path.join(dir,'challenger.json'),comparison.challenger);
    put(path.join(dir,'paired-study.json'),entry.finalStudy);
  }
  put(path.join(tmp,'record.json'),{...entry,seal:digest(entry)});
  renameSync(tmp,target);
  return status(root);
}
export function status(root) {
  const names=readdirSync(root).filter(n=>/^round-\d+$/.test(n));
  let parentSeal=null,current;
  assert.ok(names.length,'No evolution state');
  for(let i=0;i<names.length;i++){
    const dir=folder(root,i);
    const {seal,...body}=read(path.join(dir,'record.json'));
    assert.ok(body.index===i && body.parentSeal===parentSeal && digest(body)===seal,'Damaged lineage');
    assert.deepEqual(read(path.join(dir,'incumbent.json')),body.state.incumbent);
    if(body.study){
      assert.deepEqual(read(path.join(dir,'paired-study.json')),body.study);
      assert.deepEqual(read(path.join(dir,'challenger.json')),body.state.challenger);
    }
    if(body.finalStudy){
      assert.ok(!body.study && body.finalStudy.purpose==='evaluation');
      assert.deepEqual(body.finalStudy.tasks,body.holdout);
      assert.deepEqual(read(path.join(dir,'final/paired-study.json')),body.finalStudy);
      assert.deepEqual(read(path.join(dir,'final/incumbent.json')),seedPolicy());
      assert.deepEqual(read(path.join(dir,'final/challenger.json')),body.state.incumbent);
    }
    parentSeal=seal;
    current={...body,seal,dir};
  }
  return current;
}

export function start(root,{batches,holdout}) {
  assert.ok(Array.isArray(batches) && batches.length && batches.every(a=>Array.isArray(a) && a.length>=2));
  assert.ok(Array.isArray(holdout) && holdout.length,'Reserve an independent final test set');
  const {diagnostic,archiveSha256,feedback,proposal,windowSource}=bootstrap();
  const tasks=[...batches.flat(),...holdout,...diagnostic];
  assert.ok(tasks.every(t=>typeof t==='string' && /^[a-z0-9][a-z0-9-]*$/.test(t)) &&
    new Set(tasks).size===tasks.length,'Training, assessment, diagnostic and holdout tasks must be disjoint');
  const state={generation:0,incumbent:seedPolicy(),challenger:proposal.edits.length?proposal.policy:null,
    // Bootstrap labels expire here. They can suggest the first edit but
    // cannot outvote direct paired feedback in later generations.
    edits:proposal.edits,recent:[],feedbackHash:digest(feedback),tried:[]};
  const study=materialize(state,batches[0],holdout,null);
  mkdirSync(root,{recursive:true});
  assert.ok(!readdirSync(root).length,'Use a new lineage directory');
  return publish(root,{index:0,parentSeal:null,archiveSha256,windowSource,diagnostic,batches,holdout,state,study});
}
export function advance(root,campaign) {
  const head=status(root),{study,batches,holdout}=head;
  assert.ok(study?.purpose==='development','No pending challenger');
  assert.equal(study.optimizerId,optimizerId(),'Evolution code changed during round');
  assert.deepEqual(read(path.join(campaign,'paired-study.json')),study,'Wrong registered round');
  const pairs=pairedTrials(campaign,head.state.incumbent,head.state.challenger);
  const state=nextState(head.state,pairs);
  const index=head.index+1;
  const proof=pairs.map(({task,before,after,interventions,followUps})=>({task,before,after,interventions:interventions.length,followUps}));
  const nextStudy=materialize(state,batches[index],holdout,head.seal);
  return publish(root,{index,parentSeal:head.seal,scoredStudy:study.studyId,campaign:path.resolve(campaign),
    proof,feedbackSource:digest(pairs),batches,holdout,state,study:nextStudy});
}

// One-way evaluation. Never send held-out observations to the proposal engine.
export function evaluate(root,campaign){
  const {finalStudy:study,state}=status(root);
  assert.ok(study,'No frozen comparison available');
  assert.equal(study.optimizerId,optimizerId(),'Evolution code changed after freeze');
  assert.deepEqual(read(path.join(campaign,'paired-study.json')),study,'Wrong evaluation study');
  const pairs=pairedTrials(campaign,seedPolicy(),state.incumbent);
  const shared=pairs.filter(p=>p.before.score && p.after.score);
  function group(key){
    const counts=new Map();
    for(const pair of pairs)for(const [k,n] of Object.entries(pair[key].observed))
      counts.set(k,n+(counts.get(k)??0));
    const {model,endpoint}=pairs[0][key].config;
    return {passed:pairs.reduce((sum,p)=>sum+p[key].score,0),
      tokens:pairs.reduce((sum,p)=>sum+p[key].tokens,0),
      commonTokens:shared.reduce((sum,p)=>sum+p[key].tokens,0),
      model,endpoint,identities:[...counts].map(([k,requests])=>{
        const [returned,version,snapshot,fingerprint]=JSON.parse(k);
        return {returned,version,snapshot,fingerprint,requests,
          versionStatus:version || snapshot || (returned && returned!==model)?'disclosed':'具体版本未披露'};
      })};
  }
  return {studyId:study.studyId,tasks:pairs.length,common:shared.length,
    seed:group('before'),evolved:group('after'),rows:pairs.map(({task,before,after,interventions,followUps})=>
      ({task,scores:[before.score,after.score],tokens:[before.tokens,after.tokens],executedChanges:interventions.length,followUps}))};
}
export function summary(head){
  return {roundsCompleted:head.index,generation:head.state.generation,
    activePolicy:path.join(head.dir,'incumbent.json'),activeId:digest(head.state.incumbent),
    registration:head.study?head.dir:null,decision:head.state.audit??null,
    finalRegistration:head.finalStudy?path.join(head.dir,'final'):null,
    next:head.study?'awaiting_paired_trials':head.batches.length<=head.index?'roster_complete':head.state.reason,
    studyId:head.study?.studyId??null,edits:head.study?head.state.edits:[]};
}
if(process.argv[1] && pathToFileURL(process.argv[1]).href===import.meta.url) {
  const [command,root,arg,...extra]=process.argv.slice(2);
  assert.ok(root && extra.length===0 && (command==='status'?!arg:['start','advance','evaluate'].includes(command)&&arg),
    'node evolution/cycle.mjs start STATE ROSTER | advance STATE CAMPAIGN | status STATE | evaluate STATE CAMPAIGN');
  const result=command==='evaluate'?evaluate(root,arg):
    summary(command==='start'?start(root,read(arg)):command==='advance'?advance(root,arg):status(root));
  console.log(JSON.stringify(result,null,2));
}
