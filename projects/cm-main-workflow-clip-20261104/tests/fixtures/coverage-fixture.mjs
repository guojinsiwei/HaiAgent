// Synthetic coverage input. Never evidence of a real task/model run.
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {SUZController} from '../../yz_source/src/controller.mjs';
const IMAGE='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
export function writeCoverageFixture(dir,{taskId,instruction='Check dialog prerequisite',role='monitor',config={}}={}) {
  if(!taskId)throw Error('unit coverage fixture needs taskId');
  fs.mkdirSync(path.join(dir,'frames'),{recursive:true});
  const cfg={structured_context:true,adaptive_recovery:true,active_verification:false,route_feedback:false,
    role_model:'synthetic-role',solver_model:'synthetic-solver',max_output_tokens:2048,...config};
  const controller=new SUZController({taskId,instruction,structuredContext:true,adaptiveRecovery:true,
    activeVerification:cfg.active_verification,routeFeedback:cfg.route_feedback,plannerContract:cfg.planner_contract??false});
  controller.observe({base64:IMAGE});
  const context=controller.context(role);
  const files={
    'controller.json':controller.snapshot(),'config.json':cfg,'input.json':{unit_fixture:true,no_network:true,no_gui:true},
    'original-request.json':{model:cfg.role_model,temperature:0,max_tokens:cfg.max_output_tokens,messages:[
      {role:'system',content:context.system},{role:'user',content:[{type:'text',text:JSON.stringify(context.payload)},
        ...context.images.flatMap(image=>[{type:'text',text:'Screenshot '+image.id},{type:'image_url',image_url:{url:image.dataUrl}}])]}]}};
  for(const [name,value] of Object.entries(files))fs.writeFileSync(path.join(dir,name),JSON.stringify(value));
  const frameNames=files['controller.json'].frames.map(frame=>`frames/${frame.id}.png`);
  for(const name of frameNames)fs.writeFileSync(path.join(dir,name),Buffer.from(IMAGE,'base64'));
  const names=[...Object.keys(files),...frameNames];
  fs.writeFileSync(path.join(dir,'freeze.json'),JSON.stringify({unit_fixture:true,files:Object.fromEntries(names.map(name=>[name,hash(fs.readFileSync(path.join(dir,name)))]))}));
  return {fixture_dir:dir,task_id:taskId,role,stage:null,expect:{checks:[{path:'answer.verdict',equals:'uncertain'}]}};
}
