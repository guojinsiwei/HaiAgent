import fs from 'node:fs';
import {BackgroundWorker} from './lib/background.mjs';
const args=process.argv.slice(2),options={};
try {
  for(let i=0;i<args.length;i+=2){if(!['--config','--once'].includes(args[i])||!args[i+1]||options[args[i]])throw Error('usage: node background.mjs --config FILE [--once yes]');options[args[i]]=args[i+1];}
  if(!options['--config']||options['--once']&&options['--once']!=='yes')throw Error('usage: node background.mjs --config FILE [--once yes]');
  const worker=new BackgroundWorker(JSON.parse(fs.readFileSync(options['--config'],'utf8')));
  const result=await (options['--once']==='yes'?worker.runOnce():worker.serve());
  console.log(JSON.stringify({jobs:Object.values(result.jobs).map(j=>({id:j.id,status:j.status,reason:j.reason})),spent_cny:result.spent_cny,reserved_cny:result.reserved_cny}));
}catch(error){console.error(error.message);process.exitCode=1;}
