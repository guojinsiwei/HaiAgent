import fs from 'node:fs';
import assert from 'node:assert/strict';
import {zstdDecompressSync} from 'node:zlib';
import {createHash} from 'node:crypto';
import {foldSurface, deriveEventMessage} from '/EXAMPLE_WORKSPACE/delta2-evo-pilot-20261214/assets/kz/node_modules/@deepseek-ai/dsh-session/lib/index.js';
/*INCLUDE*/
const stats={};
for(const [dir,sha,bench] of jobs) {
 const data=stats[bench]??={};
 function add(group,field,n=1){
  const v=data[group]??={};
  v[field]=(v[field]||0)+n;
 }
 assert.ok(fs.realpathSync(dir).startsWith(process.cwd()+'/'));
 const files=fs.globSync('audit/device/home/sessions/*/*/session.v4.jsonl.zstd',{cwd:dir});
 assert.equal(files.length,1);
 const b=fs.readFileSync(dir+'/'+files[0]);
 assert.ok(createHash('sha256').update(b).digest('hex')===sha);
 const [, ...events]=frames(b);
 let state, lastUsage=0, lastActions=[],hist=[], lastCall, schema;
 const seen=new Set();
 for(const e of events) {
   const m=e.data;
   if(e.type==='request/header')schema=m.header.tools;
   if(e.type==='compaction/end')add('steps','compaction');
   if(e.type==='user/message'&&e.surfaceOp==='append'&&m.source?.kind==='kz-state-update') {
     const text=m.content[0].text;
     const val=JSON.parse(text.slice(text.indexOf('\n')+1));
     state=m.source.summary==='Full KZ panel'?val:decodePanelDelta(state,val);
     for(const [k,v] of Object.entries(state))add('panel',k,JSON.stringify(v).length)
   }
   if(e.type==='tool/call'&&m.name==='kz_history') {
    let a={};try{a=JSON.parse(m.arguments)}catch{}
    const k=a.query?'query':a.turn!==undefined?'turn':/^E[0-9]+$/.test(a.id)?'E':/^M[0-9]+$/.test(a.id)?'M':a.id==='context'?'context':'other';
    add('history', k+(a.offset?'-next':''));
   }
   if(e.type==='tool/call'&&m.name==='kz_update'){
    try{const a=JSON.parse(m.arguments);for(const k of ['context_update','memory','subgoals','subgoal_update','verification_evidence'])if(a[k])add('update',k)}catch{}
   }
   if(e.type==='assistant/message'){
    const acts=m.message.content.filter(x=>x.type==='tool-call');
    add('turns',acts.length===m.message.content.length?'callOnly':acts.length?'mixed':'other');
    for(const c of m.message.content) add('byContent', c.type, (c.text??JSON.stringify(c)).length);
    for(const s of foldSurface(events.slice(0,e.seq)).nodes) {
      const q=deriveEventMessage(events[s]);if(!q)continue;
      if(q.role==='assistant')for(const x of q.content)add('totals',x.type,(x.text??JSON.stringify(x)).length);
    }
   }
   if(e.type==='user/message'&&e.surfaceOp==='append'&&m.source?.kind==='kz-state-update') {
    for (const key of ['semantic_planner','exploration','memories','advice','subgoals','error_routes']) {
      const v=state[key];if(v&&!Array.isArray(v))for(const [k,x] of Object.entries(v)) add('section',key+'-'+k,JSON.stringify(x).length);
    }
    if(state.exploration?.active)add('steps','recovery');
   }
   if(e.type==='tool/result'&&e.surfaceOp==='append') {
     const text=m.message.content.map(x=>x.text||'').join('');
     const name=m.message.name??events[e.sourceEventSeqs[0]]?.data.name;
     if(m.message.isError)add('err',name);
     add('result',name);
     const which=/kz_strategy|kz_history|disallowed|denied|rejected|blocked|duplicate|stagnat|already|advisory|policy|identical|current route|repeated|not permitted|before acting|must change|kz_/i.exec(text);
     if(which&&m.message.isError)add('why',which[0].toLowerCase());
   }
   if(e.type!=='assistant/message')continue;
   const acts=m.message.content.filter(x=>x.type==='tool-call');
   const nc=acts.length;
   add('tools',nc>3?'4+':nc);
   add('steps','solver');
   if(nc===0)add('steps',m.interrupted?'interrupt':'no_tool');
   for(const act of acts) {
     const {name}=act;add('actions',name);
     let id=name+' '+act.arguments;
     if(seen.has(id))add('repeats',name);
     if(id===lastCall)add('immediate',name);
     seen.add(id);lastCall=id;
     if(name==='bash') {
      const args=JSON.parse(act.arguments||'{}'), cmd=args.command||'';
      const root=cmd.trim().split(/\s/)[0];
      const tag=['cat','sed','ls','head','tail','find','grep','rg','python','python3','git','pwd','echo','pytest','cd','nl','wc','awk','diff','bash','test'].includes(root)?root:'other';
      add('shell',tag);
      if(seen.has(cmd))add('shellRepeated',tag);
      seen.add(cmd)
     }
   }
   add('stepTypes',!nc?'text':acts.every(a=>['read','grep','glob'].includes(a.name))?'native_read':acts.every(a=>a.name==='bash')?'shell':acts.every(a=>a.name==='kz_history')?'history':acts.every(a=>a.name.startsWith('kz'))?'kz_other':'mixed');
   const {nodes}=foldSurface(events.slice(0,e.seq));
   for(const s of nodes) {
     const v=events[s], q=deriveEventMessage(v);
     if(!q)continue;
     const kind=q.source?.kind??q.role;
     const n=q.content.reduce((t,a)=>t+(a.text??JSON.stringify(a)).length,0);
     add('body',kind,n);
     if(kind==='tool')add('toolChars',q.content[0]?.text?.startsWith('Archived receipt')?'archived':(v.data.step===m.step-1?'fresh':'old'),n)
   }
   add('body','schema',JSON.stringify(schema||[]).length)
 }
}
console.log(JSON.stringify(stats))
