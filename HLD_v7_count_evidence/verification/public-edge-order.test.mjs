import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {publicEdgeOrder} from '../src/public-edge-order.mjs';

const archived=JSON.parse(readFileSync(new URL('./decision-snippets/e60-artifact.json',import.meta.url)));
const [header,...rows]=archived.contents.trimEnd().split('\n').map(line=>line.split(','));
const rule='If the direction is ambiguous, the alphabetically earlier node is the child.';
const text=`Q has no parents. ${rule}`;

test('the archived original complete table honors the public root and both conditional letter comparisons',()=>{
  const facts=publicEdgeOrder(archived.public_task,header,rows);
  assert.equal(facts.root,'U');assert.equal(facts.root_has_incoming,false);
  assert.equal(facts.source_column,'from');assert.equal(facts.destination_column,'to');
  assert.ok(archived.public_task.includes(facts.public_root_statement));assert.ok(archived.public_task.includes(facts.public_rule));
  assert.deepEqual(facts.non_root_pairs,[{parent:'Y',child:'D',earlier:'D',child_is_earlier:true},{parent:'R',child:'M',earlier:'M',child_is_earlier:true}]);
  assert.equal(facts.all_non_root_children_earlier,true);
  assert.deepEqual(publicEdgeOrder(archived.public_task,[...header].reverse(),rows.map(r=>[...r].reverse())),facts);
});

test('swapping the header alone reverses both actual pairs and points incoming edges at the root',()=>{
  const facts=publicEdgeOrder(archived.public_task,[...header].reverse(),rows);
  assert.equal(facts.root_has_incoming,true);
  assert.deepEqual(facts.non_root_pairs,[{parent:'D',child:'Y',earlier:'D',child_is_earlier:false},{parent:'M',child:'R',earlier:'M',child_is_earlier:false}]);
  assert.equal(facts.all_non_root_children_earlier,false);
  assert.match(facts.qualification,/when direction is ambiguous.*whether independent evidence resolves/iu);
});

test('another declared root and source/target schema use the same conditional measurement',()=>{
  const data=[['Q','A'],['W','C'],['F','S']];
  const facts=publicEdgeOrder(text,['source','target'],data);
  assert.equal(facts.root,'Q');assert.equal(facts.root_has_incoming,false);assert.equal(facts.public_rule,rule);
  assert.deepEqual(facts.non_root_pairs,[{parent:'W',child:'C',earlier:'C',child_is_earlier:true},{parent:'F',child:'S',earlier:'F',child_is_earlier:false}]);
  assert.equal(publicEdgeOrder(text,['source','target'],[['Q','A']]).all_non_root_children_earlier,null);
});

test('unbound or conflicting prose, invalid labels, duplicate pairs, and unknown headers leave direction unmeasured',()=>{
  for(const task of [rule,'Q has no parents.',text.replace('If the direction is ambiguous, ','Always: '),text+' C has no parents.',
    text+' For the second graph, choose the alphabetically later child.',text.replace('Q has no parents.','Suppose Q has no parents.'),
    'Example:\n'+text,'Counterexample:\n\n'+text,'## Examples\n'+text,'```text\n'+text+'\n```',text+' Q is not the root.',archived.public_task.replace('not involving U','not involving Z')]) {
    assert.equal(publicEdgeOrder(task,header,rows),null,task);
  }
  for(const [columns,data] of [[['left','right'],rows],[['src','to'],rows],[header,[['p','A']]],
    [header,[['A','A']]],[header,[['AA','B']]],[header,[['A','B'],['B','A']]],[header,Array(9).fill(['A','B'])]]) {
    assert.equal(publicEdgeOrder(text,columns,data),null);
  }
});
