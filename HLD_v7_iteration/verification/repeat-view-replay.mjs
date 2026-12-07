// Each input line contains a recorded {trial, row}. No archived command is executed.
import {createInterface} from 'node:readline';
import {matchedForegroundReceipt,repeatedOutputView} from '../src/diagnostic-feedback.mjs';

const trials=new Map();
for await(const line of createInterface({input:process.stdin,crlfDelay:Infinity})) {
  if(!line.trim())continue;
  const {trial,row}=JSON.parse(line);
  if(!trials.has(trial))trials.set(trial,{prior:null,observations:0,folded:0,first:null,stream_characters_omitted:0,longest_run:0});
  const t=trials.get(trial);
  const match=matchedForegroundReceipt(t.prior,row);
  if(match)row.identicalReceipt=match;
  const text=(row.stdout??'')+(row.stderr??'');
  const replacement=repeatedOutputView(match,[{type:'text',text}]);
  if(replacement){
    t.folded++;t.first??=row.id;t.longest_run=Math.max(t.longest_run,match.count);
    t.stream_characters_omitted+=text.length-replacement[0].text.length;
  }
  t.prior=row;t.observations++;
}
console.log(JSON.stringify(Object.fromEntries(Array.from(trials,([name,{prior,...stats}])=>[name,stats])),null,2));
