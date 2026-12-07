// Offline state-machine probe; no roles, model calls, shell checks, or deployment.
import {CompletionLedger} from '../../src/completion.mjs';
import {writeFileSync} from 'node:fs';

const ledger = new CompletionLedger();
ledger.upsert('domain-formula', {detail:'The formula constants have not been independently validated.'});
const before = structuredClone(ledger.state.gaps);
const receipt = {evidence_id:'E1', passed:true, command:{command:'python3 schema_check.py'}};
ledger.record({decision:'accept', requirements:['Output has the required CSV columns'], gaps:[], checks:[]}, [receipt], {
  scope:'unchanged', dependencies:{}, accepted:true, evidence:{E1:{id:'E1',key:'schema-only',exitCode:0,complete:true,stdout:'SCHEMA_OK',stderr:''}},
});
if (ledger.open().length !== 0) throw new Error('Expected current bulk-close behavior was not reproduced');
const report = {model_calls:0, scope:'synthetic isolated ledger transition, not an official rerun', before, after:ledger.state.gaps,
  finding:'accepted:true closes all existing gaps even without per-gap evidence mapping; semantic coverage is entrusted to the verdict'};
writeFileSync(new URL('./completion-offline-probe.json', import.meta.url), JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify(report,null,2));
