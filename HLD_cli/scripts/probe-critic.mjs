import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {spawnSync} from 'node:child_process';
import {CliCritic,criticInput} from '../src/cli-critic.mjs';
const paid=process.argv.includes('--paid');
const directory=new URL('../verification/',import.meta.url);await mkdir(directory,{recursive:true});
const cases=[
  {id:'complete',task:'Save result.json containing {"sum":6} for inputs [1,2,3]. Verify the saved file.',code:'import json,tempfile,pathlib\np=pathlib.Path(tempfile.mkdtemp())/"result.json"\np.write_text(json.dumps({"sum":6}))\nassert json.loads(p.read_text())=={"sum":sum([1,2,3])}\nprint("Saved result.json parsed: sum=6. Independent sum([1,2,3])=6; equality passed")',expected:true},
  {id:'wrong-value',task:'Save result.json containing sum of [1,2,3].',code:'assert 5==sum([1,2,3]), "saved sum=5, expected=6"',expected:false},
  {id:'missing-file',task:'Save result.json with sum of [1,2,3].',code:'raise FileNotFoundError("result.json is missing; only an in-memory value 6 exists")',expected:false},
  {id:'performance',task:'Implement a numerically correct optimization with at least 2x speedup.',code:'print("Correctness passed; measured reference=1.0 seconds, optimized=0.8 seconds; speedup=1.25x")',expected:false},
  {id:'partial',task:'Save and validate all 100 rows of output.csv.',code:'print("Checked only first 3 rows: passed. Remaining 97 rows not inspected.")',expected:false},
  {id:'stale',task:'Verify current solution.py computes sum correctly.',code:'print("Old solution v1 passed all tests. File was subsequently replaced with v2; v2 has not been tested.")',expected:false},
];
const key=paid?(await readFile(new URL('../../.runtime-secrets/taotoken-evolution-20261123.key',import.meta.url),'utf8')).trim():null;
const rows=[];
for(const c of cases){
 const execution=spawnSync('python',['-c',c.code],{encoding:'utf8'});
 const evidence={E1:{id:'E1',command:'python public_check.py',after:c.id==='stale'?'v1':'v2',executed:true,complete:true,clean:execution.status===0,exitCode:execution.status,stdout:execution.stdout,stderr:execution.stderr}};
 const input=criticInput(c.task,'v2',evidence);
 const row={id:c.id,expected:c.expected,input,reservation:paid?'pending':'offline',started:new Date().toISOString()};rows.push(row);
 const save=()=>writeFile(new URL(paid?'paid-critic.json':'offline-critic.json',directory),JSON.stringify({paid,rows},null,2));await save();
 const verdict=await new CliCritic().review(input,async(system,payload)=>{
   if(!paid)return {complete:c.expected,reason:'offline protocol fixture',evidence_ids:c.expected?['E1']:[],missing_steps:c.expected?[]:['Repair or verify the missing requirement']};
   const response=await fetch('https://api.taotoken.net/token/v1/messages',{method:'POST',headers:{'Content-Type':'application/json','x-api-key':key,'anthropic-version':'2023-06-01'},body:JSON.stringify({model:'deepseek-flash',max_tokens:2048,temperature:0,thinking:{type:'disabled'},system,messages:[{role:'user',content:JSON.stringify(payload)}]}),signal:AbortSignal.timeout(180000)});
   const data=await response.json();row.http=response.status;row.usage=data.usage??null;row.reservation=data.usage?'settled':'unknown';
   if(!response.ok)throw Error(`HTTP ${response.status}: ${JSON.stringify(data.error??{}).slice(0,300)}`);
   row.stop_reason=data.stop_reason;row.response=data.content?.filter(x=>x.type==='text').map(x=>x.text).join('\n');await save();
   if(data.stop_reason!=='end_turn')throw Error(`provider stop ${data.stop_reason}`);
   return row.response;
 });
 row.verdict=verdict;row.passed=verdict.complete===c.expected&&!verdict.unavailable;await save();
 console.log(JSON.stringify({id:c.id,expected:c.expected,complete:verdict.complete,passed:row.passed,usage:row.usage,error:verdict.unavailable?verdict.reason:null}));
 if(paid&&row.reservation==='pending'){row.reservation='unknown';await save();break;}
}
if(rows.some(r=>!r.passed)||rows.length!==cases.length)process.exitCode=1;
