import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,existsSync,readFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {guardedFetch} from './provider-guard.mjs';
const url='https://api.taotoken.net/token/v1/messages';
const frame=e=>'data: '+JSON.stringify(e)+'\n\n';
function response(bad) {
 const events=[
 {type:'message_start',message:{usage:{input_tokens:10,output_tokens:0}}},
 {type:'content_block_start',index:0,content_block:{type:'tool_use',id:'t1',name:'bash',input:{}}},
 {type:'content_block_delta',index:0,delta:{type:'input_json_delta',partial_json:bad?'{"command":"unterminated':'{"command":"echo ok"}'}},
 {type:'content_block_stop',index:0},
 {type:'message_delta',delta:{stop_reason:'tool_use'},usage:{output_tokens:5}},
 {type:'message_stop'}];
 return new Response(events.map(frame).join(''),{headers:{'content-type':'text/event-stream'}});
}
function setup(alwaysBad) {
 const directory=mkdtempSync(path.join(tmpdir(),'scheme-json-')),requests=[],settled=[];
 const budget={reserve:async(_,i)=>{requests.push(JSON.parse(i.body));return String(requests.length);},
 settle:async(l,u)=>settled.push({l,u}),halt:async()=>{}};
 const fetch=guardedFetch(async()=>response(alwaysBad||requests.length===1),{directory,budget,sleep:async()=>{},clock:()=>0});
 return {directory,requests,settled,fetch};
}
const input={method:'POST',body:JSON.stringify({model:'deepseek-flash',messages:[{role:'user',content:'Implement the evaluator.'}],stream:true})};
test('malformed tool is withheld, next paid attempt gets correction, valid response survives',async()=>{
 const s=setup(false),r=await s.fetch(url,input);
 assert.match(await r.text(),/echo ok/);
 assert.equal(s.requests.length,2);assert.equal(s.settled.length,2);
 assert.equal(s.requests[0].messages.length,1);
 assert.match(s.requests[1].messages.at(-1).content,/before any of its tools executed/);
 assert.equal(JSON.parse(input.body).messages.length,1);
 assert.ok(!existsSync(s.directory+'/provider-stop.json'));
 assert.ok(s.settled.every(x=>x.u.input_tokens===10&&x.u.output_tokens===5));
});
test('repeated malformed JSON stays bounded to three charged attempts and never returns a tool',async()=>{
 const s=setup(true);
 await assert.rejects(s.fetch(url,input),/Provider unavailable/);
 assert.equal(s.requests.length,3);assert.equal(s.settled.length,3);
 assert.equal(s.requests[2].messages.length,2);
 assert.equal(JSON.parse(readFileSync(s.directory+'/provider-stop.json')).reason,'invalid_tool_json');
});
