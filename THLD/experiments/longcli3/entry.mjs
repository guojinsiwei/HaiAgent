import {readFile} from 'node:fs/promises';
import {runTask} from './thld/src/dsh.mjs';
let raw=''; for await (const chunk of process.stdin) raw+=chunk; const input=JSON.parse(raw);
process.env.THLD_MODEL_KEY=input.key;
const result=await runTask({task:input.task,directory:'/run/result',cwd:'/app',model:{provider:'taotoken',model:'deepseek-flash',api:'anthropic-messages',baseURL:'https://api.taotoken.net/token',apiKeyEnv:'THLD_MODEL_KEY',contextWindow:128000,maxTokens:16384},limits:{maxRequests:400,maxTokens:input.probe?1:2000000,maxOutputTokens:16384,requestTimeoutMs:120000,timeoutMs:7200000}});
console.log(JSON.stringify({status:result.status,usage:result.usage.accountedTokens}));
