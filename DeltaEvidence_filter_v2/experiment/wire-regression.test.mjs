import {test} from 'node:test';
import assert from 'node:assert/strict';
import {loadTraces} from '../../DeltaEvidence_filter/experiment/traces.mjs';
import {loadAdditional} from './additional.mjs';
import {baselineView} from '../src/baseline.mjs';
import {projectEvidenceIndex} from '../src/vendor/evidence-delivery.mjs';
import {createWireDelivery,decodeFrame} from '../src/wire.mjs';

test('compact delivery reconstructs frozen displays and receipt indexes on development and new archives',async () => {
  const [dev,extra]=await Promise.all([loadTraces(),loadAdditional()]);
  const runs=[...dev.runs,...extra.runs];
  let batches=0, receipts=0;
  for (const run of runs) {
    const wire=createWireDelivery();
    let state=null, recent=[];
    for (const step of run.steps) {
      const views=step.receipts.map(baselineView);
      recent=[...recent,...views].slice(-6);
      state=decodeFrame(wire.observe(step.receipts),state);
      assert.deepEqual(state.additions,views);
      assert.deepEqual(state.index,projectEvidenceIndex({evidence:recent}).evidence);
      batches++;
      receipts+=views.length;
    }
  }
  assert.deepEqual([runs.length,batches,receipts],[28,1896,2112]);
});
