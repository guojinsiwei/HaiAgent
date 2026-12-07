// Re-validate saved real verdicts without images, models, GUI operations or source mutations.
import fs from 'node:fs';
import path from 'node:path';
import {validateVerdict as oldValidate} from '../KaM-protocol-units-20261030/src/hld-critic.mjs';
import {validateVerdict as newValidate} from '../KaM-critic-conditions-20261030/src/hld-critic.mjs';
import {CRITIC_CONDITION_RULES} from '../KaM-critic-conditions-20261030/src/critic-conditions.mjs';
const root=path.dirname(new URL(import.meta.url).pathname).replace(/^\/([A-Z]:)/,'$1');
const index=JSON.parse(fs.readFileSync(path.join(root,'snapshot/index.json')));
const rows=[];
for(const entry of index) {
  const file=path.join(root,'snapshot',entry.local,'controller.json');
  if(!fs.existsSync(file))continue;
  const state=JSON.parse(fs.readFileSync(file)),verdict=state.review;
  if(!verdict?.assessments||!verdict.task_audit||!state.verification||!state.supplied?.critic)continue;
  const verification=structuredClone(state.verification);verification.phase='review_ready';
  const validate=fn=>{
    try {const v=fn(structuredClone(verdict),structuredClone(state),structuredClone(verification));
      return {valid:true,accepted:v.accepted};
    }catch(e){return {valid:false,error:e.message};}
  };
  rows.push({task:entry.task,release:entry.release,selected:entry.selected,
    original_decision:verdict.decision,original_accepted:verdict.accepted,
    old:validate(oldValidate),new:validate(newValidate)});
}
const changed=rows.filter(r=>JSON.stringify(r.old)!==JSON.stringify(r.new));
const out={scope:'Saved real outputs through unchanged deterministic validators; not fresh model judgments',
  reviewed_attempts:rows.length,selected_attempts:rows.filter(r=>r.selected).length,
  old_valid:rows.filter(r=>r.old.valid).length,new_valid:rows.filter(r=>r.new.valid).length,
  originally_accepted:rows.filter(r=>r.original_accepted).length,
  changed_outcomes:changed.length,added_critic_system_chars:CRITIC_CONDITION_RULES.length,
  models_called:0,rows};
fs.writeFileSync(path.join(root,'offline-critic-ab.json'),JSON.stringify(out,null,2));
console.log(JSON.stringify({...out,rows:undefined},null,2));
if(changed.length)process.exitCode=1;
