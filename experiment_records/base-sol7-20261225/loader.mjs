import {readFileSync,writeFileSync,appendFileSync,realpathSync,existsSync,lstatSync} from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {registerTransport,route} from './transport.mjs';

function shell(input){
 return new Promise((resolve,reject)=>{
 const q=http.request({socketPath:'/base/broker.sock',method:'POST',path:'/command',headers:{'Content-Length':Buffer.byteLength(JSON.stringify(input))}},res=>{
 let buf='';res.setEncoding('utf8');res.on('data',x=>buf+=x);
 res.on('end',()=>{try{if(res.statusCode!==200)throw Error('Task shell unavailable');resolve(JSON.parse(buf))}catch(e){reject(e)}});
 });q.on('error',reject);q.end(JSON.stringify(input));
 });
}
function inside(root,p){
 if(typeof p!=='string'||!p)return false;
 let f=path.resolve(root,p);
 if(!f.startsWith(root+'/'))return false;
 while(f!==root){
  try{if(lstatSync(f).isSymbolicLink())return false}catch(e){if(e.code!=='ENOENT')return false}
  f=path.dirname(f);
 }
 return true;
}
export async function installSolver(ctx,{job,directory,workspace,key,budget,ingress,proxy}){
 const {experiment,task,arm,source,policyId}=job;
 if('memoryHash' in job||route.model!=='gpt-6.2-sol'||route.reasoningEffort!=='low'||directory!='/audit'||realpathSync(workspace)!==workspace)throw Error('Base identity mismatch');
 await ctx.plugin({name:'base-host',inject:['llm','tools','systemPrompt'],apply(host){
 registerTransport(host,{directory,experiment,task,arm,key,budget,ingress,proxy,firstRole:'solver'});

 host.systemPrompt.section({name:'base:scope',order:10301,interpolate:false,text:'Use the task workspace and public interfaces only. Do not seek hidden tests, reference answers, other installations of the target package, agent internals, evaluation files or system credentials. Shell commands run in an isolated task container. For files outside the workspace use bash. For AppWorld use only the documented client and public API docs.'});
 let count=0;
 host.on('tools/execute',async(ex,next)=>{
 if(++count>600)throw Error('Tool limit reached');
 const a=ex.arguments,n=ex.name;
 appendFileSync('/audit/base-tools.jsonl',JSON.stringify({name:n,time:Date.now()})+'\n');
 if(n==='bash')return {value:await shell(a)};
 if(['read','write','edit','read_image'].includes(n)&&inside(workspace,a.file_path??a.path)&&!a.url)return next();
 if(['glob','grep'].includes(n)&&(!a.path||a.path===workspace||a.path==='.'||inside(workspace,a.path))&&!JSON.stringify(a).includes('..')&&!Object.values(a).some(v=>typeof v==='string'&&v.startsWith('/')&&!v.startsWith(workspace+'/')&&v!==workspace))return next();
 throw Error('This tool or path is outside the task boundary. Use bash in the task workspace.');
 });
 }});
 writeFileSync('/audit/pair-identity.json',JSON.stringify({method:'base',task,arm,experiment,source,policyId,route,memory:false}),{flag:'wx'});
 return route;
}
