// Additional ordinary tests. Every learning sequence below is SYNTHETIC.
// No model, GUI or historical outcome is replayed as a new observation.
import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import {root,sourceLock} from '../cli.mjs';
import {ContextEvolution,validateContextEvolution,CONTEXT_FIELDS,recordKey} from '../yz_source/src/context-evolution.mjs';
import {solverContext,reserveMemories,contextLimits} from '../yz_source/src/gui-context.mjs';
import {SUZController} from '../yz_source/src/controller.mjs';
const frozen='94315f3725ccb1c40f1182de8a04f17ccedfad4f02bdc7959e421e17341b0f1f';
const config={schema_version:1,mode:'enforce',min_samples:2};
const clone=structuredClone;
const memory=(id,n=1,extra={})=>({id,kind:'finding',conclusion:`Report inspection ${id}`,condition:`Only if report condition ${id} holds; never treat this as current proof`,
  operation:'Inspect report',next_step:'Recheck editor',targets:[],evidence_ids:[`E${n}`],status:'evidence_linked_model_claim_not_verified',...extra});
const empty=()=>Object.fromEntries(CONTEXT_FIELDS.map(k=>[k,[]]));
function signal(n,ids,outcome='effective',options={}) {
  const id=`E${n}`,controller={state:{step:n,recent:[id],events:[{type:'role_applied',role:'monitor',step:n}],
    evidence:{[id]:{complete:true,executed:true,receipt_status:'unknown'}}},memory:{state:{items:ids.map(id=>memory(id))}}};
  return {controller,outcome:{evidence_id:id,memory_use:ids.map(id=>({id,decision:'apply'})),semantic_result:{evidence_id:id,outcome}},...options};
}
const feed=(x,s)=>x.observe(s.controller,s.outcome);
function rng(seed){return ()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);}
function oracleScore(rows){if(rows.length<2)return 0;const effective=rows.filter(x=>x==='effective').length;return effective-(rows.length-effective)>=2?1:effective-(rows.length-effective)<=-2?-1:0;}

test('source files match the released v0.3 lock before ordinary tests',()=>assert.equal(sourceLock(path.join(root,'yz_source')).sha256,frozen));

test('24 deterministic seeds x 100 events agree with independent per-memory window oracle across restores and duplicate signals',()=>{
  for(let seed=1;seed<=24;seed++) {
    const random=rng(seed);let x=new ContextEvolution('seed-'+seed,config);const history=new Map();let accepted=0;
    for(let n=1;n<=100;n++) {
      const ids=['M1','M2','M3','M4'].filter(()=>random()<.5),outcome=random()<.5?'effective':'ineffective';
      const s=signal(n,ids,outcome);feed(x,s);
      if(ids.length){accepted++;for(const id of ids)history.set(id,[...(history.get(id)??[]),outcome].slice(-8));}
      const before=x.snapshot();feed(x,s);assert.deepEqual(x.snapshot(),before,'duplicate E cannot reinforce a profile');
      assert.equal(x.snapshot().revision,accepted);
      for(const id of ['M1','M2','M3','M4']){assert.equal(x.score(id),oracleScore(history.get(id)??[]));assert.ok((x.snapshot().memories[id]?.length??0)<=8);}
      if(n%10===0)x=new ContextEvolution('seed-'+seed,config,JSON.parse(JSON.stringify(x.snapshot())));
    }
  }
});

test('old evidence remains deduplicated after it leaves the eight-outcome window; opposite feedback reverses preference',()=>{
  const x=new ContextEvolution('T',config);for(let i=1;i<=8;i++)feed(x,signal(i,['M1'],'effective'));
  assert.equal(x.score('M1'),1);for(let i=9;i<=16;i++)feed(x,signal(i,['M1'],'ineffective'));
  assert.equal(x.score('M1'),-1);const saved=x.snapshot();assert.equal(feed(x,signal(1,['M1'],'effective')),null);assert.deepEqual(x.snapshot(),saved);
  for(let i=17;i<=24;i++)feed(x,signal(i,['M1'],'effective'));assert.equal(x.score('M1'),1);
});

test('each exclusion guard rejects learning without changing revision, histories or input records',()=>{
  const mutations=[s=>s.controller.state.events=[],s=>s.controller.state.events[0].step=0,
    s=>s.controller.state.recent=['E99'],s=>s.controller.state.evidence.E1.complete=false,
    s=>s.controller.state.evidence.E1.executed=false,s=>s.controller.state.evidence.E1.receipt_status='failure',
    s=>delete s.controller.state.evidence.E1.receipt_status,s=>s.outcome.semantic_result.evidence_id='E99',
    s=>s.outcome.semantic_result.outcome='pending',s=>s.outcome.semantic_result.outcome='uncertain',
    s=>s.outcome.memory_use[0].decision='recheck',s=>s.outcome.memory_use[0].decision='not_applicable',
    s=>s.outcome.memory_use[0].decision='different_route',s=>s.controller.memory.state.items=[]];
  for(const mutate of mutations){const x=new ContextEvolution('T',config),s=signal(1,['M1']);mutate(s);const before=clone(s),state=x.snapshot();assert.equal(feed(x,s),null);assert.deepEqual(x.snapshot(),state);assert.deepEqual(s,before);}
});

test('only attributed extant memories learn once from a multi-memory action; conflicting duplicates cannot add samples',()=>{
  const x=new ContextEvolution('T',config),s=signal(1,['M1','M2']);
  s.outcome.memory_use=[{id:'M1',decision:'apply'},{id:'M1',decision:'apply'},{id:'M2',decision:'recheck'},{id:'M99',decision:'apply'},{id:'M0',decision:'apply'}];
  const update=feed(x,s);assert.deepEqual(update.memory_ids,['M1']);assert.equal(x.snapshot().memories.M2,undefined);assert.equal(x.snapshot().memories.M99,undefined);
  const saved=x.snapshot();s.outcome.memory_use=[{id:'M2',decision:'apply'}];assert.equal(feed(x,s),null);assert.deepEqual(x.snapshot(),saved);
});

test('checkpoint tamper matrix is rejected without mutating the supplied checkpoint',()=>{
  const x=new ContextEvolution('T',config);for(let i=1;i<=12;i++)feed(x,signal(i,['M1','M2'],i<6?'effective':'ineffective'));
  const mutators=[s=>s.task_id='other',s=>s.schema_version=2,s=>s.config.mode='shadow',s=>s.config.min_samples=1,
    s=>s.revision++,s=>s.seen.reverse(),s=>s.seen.push('E1'),s=>s.seen[0]='E0',s=>s.updates.pop(),
    s=>s.updates[0].revision=2,s=>s.updates[0].outcome='uncertain',s=>s.updates[0].causal_benefit_proven=true,
    s=>s.updates[0].profiles.M1=1,s=>s.updates[0].memory_ids.push('M1'),s=>s.updates[0].profiles.M99=0,
    s=>s.memories.M1[0].outcome=s.memories.M1[0].outcome==='effective'?'ineffective':'effective',s=>delete s.memories.M2,s=>s.memories.M1.push({evidence_id:'E99',outcome:'effective'})];
  for(const mutate of mutators){const saved=x.snapshot();mutate(saved);const before=clone(saved);assert.throws(()=>new ContextEvolution('T',config,saved));assert.deepEqual(saved,before);}
});

test('configuration boundaries fail explicitly and never coerce modes, counts or prerequisite flags',()=>{
  for(const value of [true,[],{},'enforce',{...config,mode:'off'},{...config,min_samples:'2'},{...config,min_samples:0},{...config,mode:'ENFORCE'},{...config,schema_version:'1'},{...config,extra:true}])assert.throws(()=>validateContextEvolution(value));
  for(const extra of [{structuredContext:false,adaptiveRecovery:true},{structuredContext:true,adaptiveRecovery:false}])assert.throws(()=>new SUZController({taskId:'T',instruction:'Inspect editor',...extra,contextEvolution:config}));
});

test('30 shuffled presentations preserve complete memory records and fixed slots; current history source metadata never changes',()=>{
  const x=new ContextEvolution('T',config);for(let n=1;n<=2;n++)feed(x,signal(n,['M1'],'ineffective'));for(let n=3;n<=4;n++)feed(x,signal(n,['M2'],'effective'));
  const random=rng(77),data=[memory('M1'),memory('M2',2),memory('M3',3,{disputed:{reason:'condition changed'},status:'disputed_claim_not_action_basis'}),memory('M4',4)];
  const structured={...empty(),facts:[1,2,3,4].map(n=>({text:`historical observation ${n}`,evidence_ids:[`E${n}`],frame_id:`F${n}`,current_frame_match:n===4,interpretation:true,temporal_scope:'historical'}))};
  for(let trial=0;trial<30;trial++){
    const memories=[...data].sort(()=>random()-.5),input={role:trial%2?'solver':'planner',memories,structured,currentFrame:'F4',pinnedIds:['M4']};
    const saved=clone(input),state=x.snapshot(),out=x.present(input);
    assert.deepEqual(out.memories.map(JSON.stringify).sort(),memories.map(JSON.stringify).sort());
    for(const id of ['M3','M4'])assert.equal(out.memories.findIndex(m=>m.id===id),memories.findIndex(m=>m.id===id));
    assert.deepEqual(out.structured.facts.map(JSON.stringify).sort(),structured.facts.map(JSON.stringify).sort());
    assert.deepEqual(x.snapshot(),state);assert.deepEqual(input,saved);assert.deepEqual(x.present(input),out);
  }
});

test('all context fields retain protected whole records and supplied source evidence over a budget sweep',()=>{
  const structured=Object.fromEntries(CONTEXT_FIELDS.map((k,i)=>[k,[{text:'Unrelated '+('z'.repeat(900)),frame_id:'F0',evidence_ids:['E10']},
    {text:'Current protected '+k,frame_id:'F4',evidence_ids:[`E${i+1}`,'E99'],interpretation:true}]]));
  const protectedStructured=Object.fromEntries(CONTEXT_FIELDS.map(k=>[k,[recordKey(structured[k][1])]]));
  const evidence=Object.fromEntries([1,2,3,4,10,11].map(n=>['E'+n,{id:'E'+n,frame_ids:['F0','F4'],action:{description:'Inspect '+('x'.repeat(350))}}]));
  const payload={original_task:'Exact original instruction '.repeat(150),obligations:[{id:'G0',predicate:'Retain exact original task'}],planner:{active_route:{id:'D1',memory_use:[]}},
    memory:[],visual:{frames:[{id:'F4',sha256:'f'.repeat(64)}],transitions:[]},evidence,feedback:[],recovery_items:[{evidence_id:'E11',next_step:'Inspect pending check'}],latest_transition_id:'E11'};
  const before=clone({payload,structured});let prior;
  for(const maxChars of [12000,14000,18000,26000,50000]){
    const result=solverContext(payload,structured,reserveMemories([],8000),contextLimits({maxChars,memoryChars:8000}),protectedStructured);
    for(const [i,k] of CONTEXT_FIELDS.entries()){assert.ok(result.structured_context[k].some(r=>recordKey(r)===recordKey(structured[k][1])));assert.deepEqual(result.evidence['E'+(i+1)],evidence['E'+(i+1)]);}
    assert.equal(result.evidence.E99,undefined);assert.deepEqual(result.evidence.E11,evidence.E11);
    assert.deepEqual(result.original_task,payload.original_task);assert.deepEqual(result.obligations,payload.obligations);assert.deepEqual(result.visual.frames,payload.visual.frames);
    if(prior)for(const k of CONTEXT_FIELDS)for(const row of prior.structured_context[k])assert.ok(result.structured_context[k].some(r=>recordKey(r)===recordKey(row)));
    prior=result;assert.deepEqual({payload,structured},before);
  }
});

process.env.HLD_PLANNER_PROTOCOL='2';
const base64='iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAI0lEQVR4nGP8//8/AymAiSTVDKMaiANMRKqDg1ENxACSNQAAVW0DHUvDbUgAAAAASUVORK5CYII=';
function productionSetup(){
  const c=new SUZController({taskId:'ordinary-synthetic-protocol',instruction:'Inspect the report editor',structuredContext:true,adaptiveRecovery:true,contextEvolution:config});
  c.observe({base64});c.context('planner');c.apply('planner',{task_model:{problem:'Inspect report',environment:'editor',unknowns:[]},new_routes:[{id:'N1',hypothesis:'Inspect report editor',mechanism:'Inspect report menu',target:'editor',steps:['inspect menu','read report title'],progress_signal:'report visible',abandon_when:'editor unavailable',evidence_ids:[]}],evaluations:[{route_id:'N1',suitability:.9,disposition:'retain',reason:'Inspect report',evidence_ids:[]}],evidence_ids:[],reason:'Report editor visible'});
  const act=()=>{c.propose({actions:[`pyautogui.click(${20+c.state.step}, 30)`],description:'Inspect report editor'});c.observe({base64,receipt:{status:'unknown',publicMessage:'unverified screenshot'}});};
  const response=()=>({verdict:'progress',reason:'Visible report menu',evidence_ids:[c.state.recent.at(-1)],latest_action:{evidence_id:c.state.recent.at(-1),outcome:'effective',reason:'Visible menu changed'}});
  act();c.context('monitor');c.apply('monitor',{...response(),memories:[{kind:'finding',conclusion:'Report menu available',condition:'Only while the editor report menu is visible',evidence_ids:['E1']}]});
  const id=c.memory.state.items[0].id;c.planner.queue('route_window',['E1']);c.context('planner');
  c.apply('planner',{new_routes:[],evaluations:[{route_id:c.planner.active().id,suitability:.9,disposition:'retain',reason:'Inspect report',evidence_ids:[]}],evidence_ids:[],reason:'Inspect report',memory_review:{ids:[id],decision:'apply',observed_result:'Report menu visible',applicability:'Check current menu',reason:'Inspect report condition'}});
  act();return {c,act,response};
}

test('production rejection matrix cannot train, admit malformed memory, or change subsequent source screenshots',()=>{
  const mutators=[a=>a.evidence_ids=['E999'],a=>a.frame_ids=['F999'],a=>a.latest_action.evidence_id='E1',a=>a.latest_action.outcome='success',
    a=>a.memories={},a=>a.verdict='accept',a=>{a.latest_action.outcome='ineffective';delete a.latest_action.next_step;},a=>a.memories=[{kind:'finding',condition:'c',conclusion:'bad',evidence_ids:['E999']}]];
  for(const mutate of mutators){const {c,response}=productionSetup();const ctx=c.context('monitor'),saved=c.snapshot(),answer=response();mutate(answer);
    assert.throws(()=>c.apply('monitor',answer));const after=c.snapshot();
    assert.deepEqual(after.contextEvolution,saved.contextEvolution);assert.deepEqual(after.memory,saved.memory);assert.deepEqual(after.memoryOutcomes,saved.memoryOutcomes);
    assert.deepEqual(c.context('monitor').images,ctx.images);
    c.apply('monitor',response());assert.equal(c.snapshot().contextEvolution.revision,1);
  }
});

test('stale production Monitor context cannot train after observation advances; valid current feedback can',()=>{
  const {c,act,response}=productionSetup();c.context('monitor');const stale=response(),before=c.snapshot().contextEvolution;
  act();assert.throws(()=>c.apply('monitor',stale),/stale/);assert.deepEqual(c.snapshot().contextEvolution,before);
  c.context('monitor');c.apply('monitor',response());assert.equal(c.snapshot().contextEvolution.revision,1);
});

test('ordinary tests leave runtime source immutable',()=>assert.equal(sourceLock(path.join(root,'yz_source')).sha256,frozen));
