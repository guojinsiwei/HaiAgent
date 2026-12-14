// Diagnostic replay only. Stop at the first decision that could change the trace.
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {configuration} from '../src/policy.mjs';
import {parseReviewPolicy} from '../src/review-timing.mjs';

const archive=JSON.parse(readFileSync(process.argv[2],'utf8'));
function first(steps,threshold) {
  const reviewTimingPolicy=parseReviewPolicy({version:5,stallThreshold:3,historyRepeats:threshold});
  let planner;
  for (const [index,step] of steps.entries()) {
    const {revision,pending,clock,lastClock,actions,window,beforeNextTurn,unresolved,...page}=step;
    assert.ok(Number.isSafeInteger(actions) && Number.isSafeInteger(window) && Number.isSafeInteger(unresolved) &&
      typeof beforeNextTurn==='boolean','Use the checked archive with native window and turn boundary records');
    if (!revision || pending) {planner=null;continue;}
    if (planner?.state.revision!==revision) {
      planner=new SemanticPlanner(configuration({semanticPlannerEnabled:true,semanticRouteWindow:window,monitorEnabled:false,reviewTimingPolicy}));
      const s=planner.state;
      s.phase='solving';
      s.revision=revision;
      s.active='D1';
      s.routes=[{id:s.active,executions:0,reviewed_at:0}];
      s.timing={receipts:[]};
      s.lastAttemptClock=lastClock;
    }
    planner.active().executions=actions;
    planner.observeHistory(page);
    if (!beforeNextTurn || unresolved) continue;
    planner.reviewHistory(clock,page.scope,page.tools);
    if (planner.due(clock)) {
      const signal=planner.state.pending.history;
      let following=0;
      for(let i=index+1;i<steps.length;i++) {
        const a=steps[i];
        if(a.tools!==page.tools+i-index || a.revision!==revision || a.scope!==page.scope ||
            !planner.state.timing.pages.some(p=>p.id===a.id && p.offset===a.offset && p.hash===a.hash)) break;
        following++;
      }
      return {tool:page.tools,request:page.request,revision,actions,repeatTurns:signal.repeats,pages:signal.pages,
        additionalIdenticalLookups:following};
    }
  }
  return null;
}
const trials=archive.map(({steps,...t})=>({...t,reads:steps.length,history3:first(steps,3),history5:first(steps,5)}));
const summary={};
for(const arm of ['history3','history5']){
  const hits=trials.filter(t=>t[arm]);
  summary[arm]={hits:hits.length,onOriginalPass:hits.filter(t=>t.score===1).length,
    onOriginalFail:hits.filter(t=>t.score===0).length,
    followedByMoreRepeats:hits.filter(t=>t[arm].additionalIdenticalLookups>0).length,
    subsequentLookups:hits.reduce((sum,t)=>sum+t[arm].additionalIdenticalLookups,0)};
}
console.log(JSON.stringify({scope:'Retrospective first opportunity only. Scope inferred from last native outcome. No reconstructed background activity, promotion, new scores or token savings.',
  modelCalls:0,n:trials.length,uniqueTasks:new Set(trials.map(t=>t.task)).size,
  pages:trials.reduce((s,t)=>s+t.reads,0),summary,trials},null,2));
