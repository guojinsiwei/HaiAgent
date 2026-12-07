import test from 'node:test';
import assert from 'node:assert/strict';
import { requirementCatalog } from '../src/public-contract.mjs';
import { reviewCoverage } from '../src/review-policy.mjs';

test('a format receipt leaves the requested measurement uncovered',()=>{
  const instruction='The input contains a voltage trace. Measure the duration and return the value in seconds.\n\nThe file should contain one decimal number.';
  const catalog=requirementCatalog(instruction,{includeProse:true});
  assert.deepEqual(catalog.map(x=>x.quote),[
    'The file should contain one decimal number.',
    'Measure the duration and return the value in seconds.'
  ]);
  const format=catalog[0].quote;
  const receipt={evidence_id:'E2',passed:true,requirement_quotes:[format],basis:{level:'attributed_correctness_basis'}};
  const verdict={requirements:[format],requirement_evidence:[{requirement_quote:format,evidence_ids:['E2'],reason:'Numeric format verified.'}]};
  assert.deepEqual(reviewCoverage(verdict,[receipt],instruction,catalog),{valid:false,missing:['Q2']});
});

test('examples and background narrative do not add requirements',()=>{
  const instruction='Write the summary to disk.\n\nFor example, one lab used a chart. Measure the axes and save the estimates.\n\n## Background\nThe previous team kept a diagram. Fit the curve and return the coefficients.';
  assert.deepEqual(requirementCatalog(instruction,{includeProse:true}).map(x=>x.quote),['Write the summary to disk.']);
});
