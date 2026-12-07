// Future isolated deployment entry. No model calls until explicitly launched.
import {runTask} from './thld/src/dsh.mjs';
let raw='';for await(const chunk of process.stdin)raw+=chunk;
const input=JSON.parse(raw);process.env.THLD_MODEL_KEY=input.key;
const result=await runTask({task:input.task,directory:'/logs/agent/thld',cwd:process.cwd(),
  policySource:{kind:'baseline',version:'T-HLD-0.5.3'},
  runtimeFacts:['Portable Python is available at /opt/kz-python/bin/python3, matching the public HLD runtime. Use it if python/python3 is absent. Third-party libraries are not guaranteed; inspect their versions and install public dependencies as needed.'],
  model:{provider:'taotoken',model:'deepseek-flash',api:'anthropic-messages',baseURL:'https://api.taotoken.net/token',apiKeyEnv:'THLD_MODEL_KEY',contextWindow:128000,maxTokens:16384,temperature:0,thinking:false,reasoningEfforts:{off:'off',high:'high'}},
  limits:{maxRequests:400,maxTools:600,maxTokens:null,inputCeilingTokens:128000,maxCostMicroCny:8000000,auxiliaryMaxOutputTokens:16384,maxOutputTokens:16384,requestTimeoutMs:180000,timeoutMs:7200000}});
console.log(JSON.stringify({status:result.status,tokens:result.usage.accountedTokens}));
