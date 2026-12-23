// Replay the JS controller using withheld-group rules, without a predeclared action.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {r6Choose} from '../context.mjs';

const read=name=>JSON.parse(readFileSync(new URL('../audit/'+name+'.json',import.meta.url)));
const data=read('history-r6'), oof=read('group-eval');
const groups=new Map(oof.groups.map(g=>[JSON.stringify([g.domain,g.group]),g.rules]));
const selected=new Map();
for(const {domain,state,context,group,task} of data.rows){
  const action=r6Choose(groups.get(JSON.stringify([domain,group])),domain,state,context);
  selected.set(task,action);
}
assert.equal(selected.size,oof.tasks.length);
for(const t of oof.tasks)assert.equal(t.action,selected.get(t.task));
assert.equal(r6Choose(read('generation-0').policy.rules,'appworld','solo',{}),'native');
console.log(JSON.stringify({identical:selected.size,changed:[...selected.values()].filter(a=>a!=='native').length}));
