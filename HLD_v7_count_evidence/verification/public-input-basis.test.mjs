import test from 'node:test';
import assert from 'node:assert/strict';
import {publicInputBasis,inputObservationContext} from '../src/public-input-basis.mjs';

const recover='Your first task is to recover the underlying DAG using the provided data.';
test('input history must bind current source bytes and exclude target-derived or incomplete observations',()=>{
  const fp='file:'+'a'.repeat(64), deps={'raw.csv':fp}, basis={input:'raw.csv',output:'result.csv'};
  const row={id:'E2',executed:true,complete:true,exitCode:0,dependenciesBefore:deps,dependenciesAfter:deps,command:'head raw.csv',stdout:'a,b'};
  const {prior_input_observations:history}=inputObservationContext(basis,{dependencies:deps,evidence:[
    row,{...row,id:'E3',command:'cat other/raw.csv'},{...row,id:'E4',command:'head raw.csv result.csv'},
    {...row,id:'E5',dependenciesBefore:{}},{...row,id:'E6',exitCode:1},{...row,id:'E7',complete:false},
    {...row,id:'E8',command:'head rawXcsv'},{...row,id:'E9',stdout:'x'.repeat(2000)}]});
  assert.deepEqual(history.map(r=>r.evidence_id),['E2','E9']);
  assert.ok(history[1].observed_output.length<=850);
  assert.deepEqual(inputObservationContext(basis,{dependencies:{},evidence:[row]}),{});
});
const publicExcerpt=`You are provided with a dataset sample from a Bayesian Network in /app/bn_sample_10k.csv.
${recover}

Here is some information about the original DAG that you may find useful:
  - U has no parents
  - There are six total edges in the DAG that the data was sampled from

Once you have found a DAG take the following steps:
1) Save the edges of the DAG to /app/learned_dag.csv in the format:
   to,from
   A,B
   C,D
   ...
2) Learn a Bayesian Network from the data in /app/bn_sample_10k.csv using the DAG you recovered.
3) Perform a causal intervention on Y, setting its value to 0.0.
4) Save the edges of the intervened BN to /app/intervened_dag.csv in the same format as above.`;

test('the archived public instructions link the recovered object to its data and its own deliverable',()=>{
  const basis=publicInputBasis(publicExcerpt,'learned_dag.csv');
  assert.equal(basis.input,'bn_sample_10k.csv');
  assert.equal(basis.output,'learned_dag.csv');
  assert.equal(basis.public_requirement,recover);
  assert.match(basis.test,/independent result.*named input/iu);
  assert.deepEqual(publicInputBasis(publicExcerpt,'/app/learned_dag.csv'),basis);
  for(const name of ['intervened_dag.csv','bn_sample_10k.csv','out/learned_dag.csv'])assert.equal(publicInputBasis(publicExcerpt,name),null);
});

test('explicit source and destination also bind outside the archived domain',()=>{
  const task='Calculate the weekly totals from `inputs/daily.tsv` and write the result to `reports/weekly.json`.';
  const basis=publicInputBasis(task,'reports/weekly.json');
  assert.equal(basis.input,'inputs/daily.tsv');
  assert.equal(basis.public_requirement,task);
  const lines='The input file is provided at /app/data/readings.csv. Reconstruct the histogram using the input file. Save the histogram to hist.tsv.';
  assert.equal(publicInputBasis(lines,'hist.tsv').input,'data/readings.csv');
});

test('ambiguous inputs, optional examples, different objects and downstream modifications have no advisory link',()=>{
  const task='Compute the trend using the provided data. Save the trend to out.csv.';
  const source='The source dataset is raw.csv.';
  const direct='Compute the trend from raw.csv.';
  for(const text of [task, source+' Save the trend to out.csv.', source+' '+task.replace('Save the trend','Save the samples'),
    source+' The input file is extra.csv. '+task, 'You are provided with an example in print.csv. '+task,
    'Do not compute the trend from raw.csv. Save the trend to out.csv.',
    'Example:\n'+direct+' Save the trend to out.csv.', '## Examples\n'+direct+' Save the trend to out.csv.',
    '```text\n'+direct+' Save the trend to out.csv.\n```',
    direct+' Modify the trend. Save the trend to out.csv.',direct+' Build a histogram. Save it to out.csv.',
    direct+' Compute the trend from other.csv. Save the trend to out.csv.',
    'Compute the trend from out.csv. Save it to out.csv.',
    'Compute the trend from ../inputs.csv. Save it to out.csv.',
    'Compute the trend from /else/inputs.csv. Save it to out.csv.'])assert.equal(publicInputBasis(text,'out.csv'),null,text);
});
