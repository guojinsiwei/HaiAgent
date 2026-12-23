import {createInterface} from 'node:readline';
import {describe,FEATURE_NAMES} from './features.mjs';

// Only the shared fixed feature dictionary crosses the subprocess boundary.
const rl=createInterface({input:process.stdin,crlfDelay:Infinity});
console.log(JSON.stringify(FEATURE_NAMES));
for await (const line of rl) {
  const contexts=JSON.parse(line);
  console.log(JSON.stringify(contexts.map(c=>{
    const {features}=describe(c);
    return FEATURE_NAMES.map(k=>features[k]?1:0).join('');
  })));
}
