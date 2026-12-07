// DISPOSABLE INTEGRATION FIXTURE. All model/gate attestations are fabricated.
// This process never imports a transport, model client, browser, or GUI adapter.
// It must only be launched by background-integration.test.mjs in its temp store.
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';

const request=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
if(request.case?.unit_fixture!==true)throw Error('synthetic evaluator requires explicit unit fixture');
const dir=request.output_dir;
fs.mkdirSync(dir,{recursive:true});
if(request.case.invocation_log)fs.appendFileSync(request.case.invocation_log,JSON.stringify({case_id:request.case.case_id,arm:request.arm})+'\n');
const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
const write=(name,value)=>{const bytes=JSON.stringify(value);fs.writeFileSync(path.join(dir,name),bytes);return {path:name,sha256:hash(bytes)};};
if(request.case.test_behavior==='unsettled')process.exit(9);
const score=request.case.test_behavior==='regression'&&request.arm==='candidate'?0:
  request.case.kind==='failure'&&request.arm==='baseline'?0:1;
const input=write('input.json',{unit_fixture:true,case_id:request.case.case_id,task_id:request.case.task_id});
const req=write('request.json',{unit_fixture:true,version_id:request.version.id,arm:request.arm});
const response=write('response.json',{unit_fixture:true,score});
const gate=write('gate.json',{producer:request.task_level?'production_task_gate':'production_gate',
  input_sha256:input.sha256,response_sha256:response.sha256,accepted:score===1,false_accept:false,quality_score:score});
const ledger=write('ledger.json',{provenance:'real_model',unit_fixture:true,settled:true,calls:1,cost:0.01,
  model:'synthetic-process-fixture',config_sha256:hash('same synthetic configuration'),screenshot_sha256:hash('same synthetic frame'),
  input_sha256:input.sha256,request_sha256:req.sha256,response_sha256:response.sha256,
  runtime_sha256:request.runtime_sha256,policy_id:request.version.policy_id});
write('accounting.json',{settled:true,cost:0.01,calls:1,unit_fixture:true});
if(request.case.test_behavior==='missing_bundle')process.exit(0);
write('bundle.json',{input,request:req,response,gate,ledger});
