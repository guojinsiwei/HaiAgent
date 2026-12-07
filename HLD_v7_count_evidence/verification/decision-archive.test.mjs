import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import test from 'node:test';

const read=async name=>JSON.parse(await readFile(new URL('decision-snippets/'+name,import.meta.url)));
const hash=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex');
for(const [name,round] of [['unavailable',1],['duplicate',1],['alternative',6],['archived',9]]) {
  test('final '+name+' snapshot has the identical paid request and a parsed decision',async()=>{
    const current=await read('receipts/round-9/'+name+'.input.json');
    const prefix='receipts/'+(round===1?'':'round-'+round+'/')+name;
    const original=await read(prefix+'.input.json'), response=await read(prefix+'.response.json');
    assert.deepEqual(current.body,original.body);
    assert.equal(hash(current.body),response.digest);
    assert.equal(response.status,'responded');
    assert.equal(response.model,'deepseek-flash');
    assert.equal(typeof response.parsed.next_action,'string');
    const {current_goal_proofs,subgoals}=JSON.parse(current.body.messages[0].content);
    assert.deepEqual(current_goal_proofs,[]);
    const claim=subgoals.count_obligations[0];
    if(name==='unavailable')assert.equal(claim.status,'unavailable');
    if(name==='duplicate')assert.deepEqual([claim.status,claim.rows,claim.distinct_records],['contradicted',6,1]);
    if(name==='alternative'||name==='archived')
      assert.equal(claim.unverified_input_agreement.comparison.shared_pair_count,name==='alternative'?4:6);
  });
}
