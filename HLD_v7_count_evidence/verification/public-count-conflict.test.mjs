import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {publicCountConflicts} from '../src/public-count-conflict.mjs';
import {submissionPaths} from '../src/submission-review.mjs';

const archived=JSON.parse(await readFile(new URL('./decision-snippets/e60-artifact.json',import.meta.url)));
const learned=archived.artifact,intervened='intervened_dag.csv',unrelated='final_bn_sample.csv';
const measured=source=>({status:'contradicted',source,expected:6,entity:'edges',fingerprint:'file:'+'a'.repeat(64)});
function conflicts(task,items=[measured(learned)],requested=items.map(o=>o.source)) {
  return publicCountConflicts(task,requested,items,Object.fromEntries(items.map(o=>[o.source,o.fingerprint]))).map(o=>o.source);
}
test('the actual public task counts edges of the recovered DAG; the intervention and sample have separate conditions',()=>{
  const all=[learned,intervened,unrelated].map(measured);
  assert.deepEqual(conflicts(archived.public_task,all),[learned]);
  assert.deepEqual(conflicts(archived.public_task,all,[intervened,unrelated]),[]);
});
test('direct declarative and imperative instructions bind to the specified path and unit',()=>{
  assert.deepEqual(conflicts('Write exactly six edges to /app/learned_dag.csv.'),[learned]);
  assert.deepEqual(conflicts('learned_dag.csv must contain six edges. intervened_dag.csv must contain six edges.',
    [measured(learned),measured(intervened)]),[learned,intervened]);
  assert.deepEqual(conflicts('learned_dag.csv must contain six nodes.'),[]);
  assert.deepEqual(conflicts('learned_dag.csv must contain six rows.'),[]);
  assert.deepEqual(conflicts('learned_dag.csv must contain six distinct rows.',[{...measured(learned),entity:'rows'}]),[learned]);
  assert.deepEqual(conflicts('graphs/learned_dag.csv must contain six edges.'),[]);
});
test('a generated goal, a conflicting exact count, bounds, conditions and disjunctions cannot veto',()=>{
  for(const task of [
    'Export the network to learned_dag.csv.',
    'learned_dag.csv must contain five edges. learned_dag.csv must contain six edges.',
    'learned_dag.csv must contain at least six edges.', 'learned_dag.csv must contain no more than six edges.',
    'learned_dag.csv must contain 6–8 edges.', 'learned_dag.csv must contain six or seven edges.',
    'learned_dag.csv must contain at most six edges.', 'learned_dag.csv must contain about six edges.',
    'If suitable, write six edges to learned_dag.csv.', 'Do not write six edges to learned_dag.csv.',
    'learned_dag.csv must contain six edges if enabled.', 'learned_dag.csv must contain six edges. Duplicate edges are permitted.',
    'For example:\n- Write six edges to learned_dag.csv.', 'learned_dag.csv contains six edges. Remove five edges and save the result to learned_dag.csv.',
    'The graph has six edges. Remove one edge from the graph. Save the edges of the graph to learned_dag.csv.',
    'Write six edges to learned_dag.csv or intervened_dag.csv.',
    'There are six edges in the network. Save the edges of the network to learned_dag.csv. Save the edges of the network to intervened_dag.csv.',
    'There are six edges in the network. Save the edges of the other network to learned_dag.csv.'
  ])assert.deepEqual(conflicts(task),[],task);
});
test('each conflict requires an observed contradiction and the current hash of a requested file',()=>{
  const o=measured(learned),task='learned_dag.csv must contain six edges.';
  assert.deepEqual(publicCountConflicts(task,[learned],[o],{[learned]:'file:'+'b'.repeat(64)}),[]);
  assert.deepEqual(publicCountConflicts(task,[learned],[o],{}),[]);
  for(const status of ['unavailable','confirmed','unverified'])assert.deepEqual(conflicts(task,[{...o,status}]),[]);
  assert.deepEqual(conflicts(task,[{...o,fingerprint:'unknown'}]),[]);
});

test('submission paths, original public text and the final artifact all refer to the same target',()=>{
  const evaluate=(task,root='/app')=>{
    const items=[learned,intervened,unrelated].map(measured),paths=submissionPaths(task,root);
    assert.ok(paths.includes(learned));
    return publicCountConflicts(task,paths,items,Object.fromEntries(items.map(o=>[o.source,o.fingerprint])),root).map(o=>o.source);
  };
  assert.deepEqual(evaluate(archived.public_task),[learned]);
  assert.deepEqual(evaluate('learned_dag.csv must contain exactly six edges.'),[learned]);
  assert.deepEqual(submissionPaths('input.csv must contain six rows. Write the output to out.csv.','/app'),['out.csv']);
  assert.deepEqual(evaluate('Save the edges to learned_dag.csv. learned_dag.csv must contain exactly six edges.'),[learned]);
  assert.deepEqual(evaluate('Write a table to learned_dag.csv. /app/learned_dag.csv must contain six edges.','/tmp/work'),[]);
  assert.deepEqual(evaluate('Write six edges to learned_dag.csv. Then remove five entries from learned_dag.csv and save it.'),[]);
  assert.deepEqual(evaluate('Write six edges to learned_dag.csv. Then delete five of them.'),[]);
  assert.deepEqual(evaluate('There are six edges in the DAG.\n1) Save the edges of the DAG to learned_dag.csv.\n2) Update the DAG by deleting five edges and overwrite learned_dag.csv.'),[]);
  for(const gap of ['\n','\n\n'])assert.deepEqual(evaluate('Write a report to learned_dag.csv.\nDo not follow this example:'+gap+'- Write six edges to learned_dag.csv.'),[]);
});
