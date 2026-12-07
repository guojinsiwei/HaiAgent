from pathlib import Path
import json
root=Path(__file__).resolve().parents[1]
def edit(name,old,new):
 p=root/name;s=p.read_text(encoding='utf-8');assert old in s,(name,old[:90]);p.write_text(s.replace(old,new),encoding='utf-8')
edit('src/controller.mjs',"import {reviewKey", "import {criticPayload,retrieveTransient,PLANNER_CONTRACT} from './critic-evidence.mjs';\nimport {reviewKey")
edit('src/controller.mjs','hldCritic=false, state = null','hldCritic=false, plannerContract=false, state = null')
edit('src/controller.mjs','this.hldCritic=hldCritic;','this.hldCritic=hldCritic;this.plannerContract=plannerContract;')
edit('src/controller.mjs','this.state.activeRoleErrors??={};','this.state.activeRoleErrors??={};this.state.transientFrames??=[];')
edit('src/controller.mjs',"receipt = {status:'unknown',publicMessage:'No execution receipt supplied'}})","receipt = {status:'unknown',publicMessage:'No execution receipt supplied'}, keyframes=[]})")
edit('src/controller.mjs',"this.event('observation',{frame_id:id,sha256:frame.sha256});", """// Historical samples are bound to the actual pending action's observation, never new actions.
    for(const [index,k] of keyframes.entries()) {
      check(txt(k.base64)&&Number.isFinite(k.offset_seconds)&&k.offset_seconds>=0,'invalid transient sample');
      const kid=`T${step}_${index}`,raw=Buffer.from(k.base64,'base64');
      const f=this.visual.addFrame({taskId:this.taskId,id:kid,step,phase:'observation',bytes:raw,mime:'image/png'});
      check(f.sha256===k.source_sha256,'transient screenshot hash mismatch');
      const record={...f,evidence_id:pending?`E${step}`:null,offset_seconds:k.offset_seconds,
        ocr_text:String(k.ocr_text??'').slice(0,12000),historical:true};
      this.state.frames.push(f);this.state.transientFrames.push(record);
    }
    this.event('observation',{frame_id:id,sha256:frame.sha256,keyframes:keyframes.length});""")
edit('src/controller.mjs',"const transitions=[...new Set", "const transitions=[...new Set") if False else None
edit('src/controller.mjs',"// Limit original image recall to two memory records, retaining textual recall of four.","""const keyframes=role==='critic'?retrieveTransient(this.state.transientFrames,
      [this.instruction,...this.state.obligations.map(o=>o.predicate+' '+(o.evidence_requirement??''))].join(' '),transitions):[];
    for(const k of keyframes)if(k.evidence_id&&!transitions.includes(k.evidence_id))transitions.push(k.evidence_id);
    // Limit original image recall to two memory records, retaining textual recall of four.""")
edit('src/controller.mjs',"extraFrameIds:role==='critic'&&['audit','verdict'].includes(stage)?['F0']:[]", "extraFrameIds:[...(role==='critic'&&['audit','verdict'].includes(stage)?['F0']:[]),...keyframes.map(k=>k.id)]")
edit('src/controller.mjs','const payload={task_id:','let payload={task_id:')
edit('src/controller.mjs',"return {system,payload,images:visual.frames};", """if(this.plannerContract&&role==='planner'&&stage==='contract') {
      system=PLANNER_CONTRACT;
      payload={task_id:this.taskId,original_task:this.instruction,stage,frame_id:this.state.current};
      return {system,payload,images:visual.frames.filter(f=>f.id===this.state.current)};
    }
    if(this.hldCritic&&role==='critic') {
      payload=criticPayload(payload,visual,keyframes);
      system+='\\nOther roles completion/progress opinions are omitted. Check raw evidence neutrally; do not presume success or failure. Historical T frames are time-local observations tied to E actions; inspect their original pixels. OCR is only a retrieval hint. Historical events cannot prove current persistence. Audit checklist omissions against G0.';
    }
    return {system,payload,images:visual.frames};""")
edit('src/controller.mjs',"if(role==='converter') {\n      check", "if(role==='planner'&&stage==='contract') {\n      check(this.plannerContract,'Planner contract disabled');this.acceptContract(answer,'planner');\n    } else if(role==='converter') {\n      check")
a="""        check(Array.isArray(answer.obligations)&&answer.obligations.length>0,'critic obligations required');"""
s=(root/'src/controller.mjs').read_text();start=s.index(a);end=s.index("      } else {\n        check(this.state.contractReady",start)
s=s[:start]+"        check(!this.plannerContract,'Checklist belongs to Planner');this.acceptContract(answer,'critic');\n"+s[end:]
(root/'src/controller.mjs').write_text(s,encoding='utf-8')
edit('src/controller.mjs','  refs(role, ids, minimum=1) {',"""  acceptContract(answer,author) {
    check(!this.state.contractReady,'obligations immutable');
    check(Array.isArray(answer.obligations)&&answer.obligations.length>0,'obligations required');
    const ids=new Set();
    for(const o of answer.obligations) {
      check(/^G\\d+$/.test(o.id)&&!ids.has(o.id)&&txt(o.quote)&&this.instruction.includes(o.quote)&&txt(o.predicate),'invalid public obligation');ids.add(o.id);
      if(author==='planner')check(txt(o.evidence_requirement)&&['final_state','historical_event'].includes(o.temporal_scope),'require evidence requirement and temporal scope');
    }
    const rows=answer.obligations.map((o,i)=>({id:ids.has('G0')?`G${i+1}`:o.id,quote:o.quote,predicate:o.predicate,
      ...(author==='planner'?{evidence_requirement:o.evidence_requirement,temporal_scope:o.temporal_scope}:{})}));
    this.state.obligations.push(...rows);this.state.contractReady=true;
    this.state.contractVersion={version:1,author,hash:digest(this.state.obligations)};
    this.event('acceptance_checklist_frozen',{...this.state.contractVersion,obligations:clone(this.state.obligations)});
  }
  refs(role, ids, minimum=1) {""")
# Prevent unrelated staged contract errors from disabling a valid route.
edit('python/runtime.py','"hldCritic": config.get("hld_critic",False),','"hldCritic": config.get("hld_critic",False),\n            "plannerContract":config.get("planner_contract",False),')
edit('python/suz_agent.py',"if role=='planner':\n        p=context", "if role=='planner' and stage!='contract':\n        p=context")
edit('python/suz_agent.py',"    return message\n", "    if role=='planner' and stage=='contract':message+=' Return obligations with quote, predicate, evidence_requirement and temporal_scope. Quotes must be exact task substrings. Do not supply route fields or completion claims.'\n    return message\n")
edit('python/suz_agent.py','if self.observation_sync:\n            context',"if self.observation_sync and role!='critic':\n            context")
edit('python/suz_agent.py','"receipt":self.feedback or', '"keyframes":obs.get("transient_keyframes",[]) if self.mode=="suz" else [],\n                "receipt":self.feedback or')
edit('python/suz_agent.py','not self._role("critic", "plan")','not self._role("planner", "contract") if False else False') if False else None
edit('python/suz_agent.py','schedule["contract"] and not self._role("critic", "plan")','schedule["contract"] and not self._role("planner" if self.config.get("planner_contract") else "critic", "contract" if self.config.get("planner_contract") else "plan")')
for name in ['python/run_osworld.py','integrations/webarena_verified/web_worker.py']:
 edit(name,"'observation_sync':obs.get('observation_sync')}","'observation_sync':obs.get('observation_sync'),'transient_keyframes':obs.get('transient_keyframes',[])}")
edit('src/rpc.mjs',"fs.mkdirSync(path.join(directory,'frames'),{recursive:true});", """fs.mkdirSync(path.join(directory,'frames'),{recursive:true});
        for(const [i,k] of (request.value.keyframes??[]).entries())
          fs.writeFileSync(path.join(directory,'frames',`T${controller.state.step}_${i}.png`),Buffer.from(k.base64,'base64'));""")
edit('python/ui_interruptions.py',"result.update(classify_lines(lines),status='ok')", "result.update(classify_lines(lines),status='ok',text='\\n'.join(r['text'] for r in lines))")
# Temporal samples kept verbatim on disk; only independently retrieved frames enter Critic context.
edit('python/gui_sync.py','import hashlib,io,json,time','import base64,hashlib,io,json,time')
edit('python/gui_sync.py','self.ocr=ocr if ocr',"self.keep_keyframes=options.get('keyframes',False)\n        self.ocr=ocr if ocr")
edit('python/gui_sync.py',"latest=None;ocr_result={};reason='sampling_window_elapsed';last_capture=None", """latest=None;ocr_result={};reason='sampling_window_elapsed';last_capture=None
        captures={}
        def retain(raw):
            if not self.keep_keyframes:return
            digest=hashlib.sha256(raw).hexdigest()
            if digest in captures:return
            captured=self.clock()-start
            result=self.ocr.inspect(raw)
            row={'source_sha256':digest,'offset_seconds':round(captured,4),
                'ocr_text':result.get('text',''),'base64':base64.b64encode(raw).decode()}
            captures[digest]=row
            if self.directory:
                folder=self.directory/'sampled-frames';folder.mkdir(parents=True,exist_ok=True)
                target=folder/(digest+'.png')
                if not target.exists():target.write_bytes(raw)
                with (folder/'index.jsonl').open('a',encoding='utf-8') as stream:
                    stream.write(json.dumps({k:v for k,v in row.items() if k!='base64'}|{'sequence':self.serial+1,'phase':phase})+'\\n')""")
edit('python/gui_sync.py','latest=raw;last_capture=self.clock();samples+=1','latest=raw;last_capture=self.clock();samples+=1;retain(raw)')
edit('python/gui_sync.py','samples+=1;last_capture=self.clock();check=', 'samples+=1;last_capture=self.clock();retain(confirm);check=')
edit('python/gui_sync.py',"return {**obs,'screenshot':latest,'observation_sync':record}","return {**obs,'screenshot':latest,'observation_sync':record,'transient_keyframes':[v for k,v in captures.items() if k!=digest]}")
p=root/'config/example.json';cfg=json.loads(p.read_text());cfg['planner_contract']=True;cfg['gui_sync']['keyframes']=True;p.write_text(json.dumps(cfg,indent=2),encoding='utf-8')
print('implemented independent candidate')
