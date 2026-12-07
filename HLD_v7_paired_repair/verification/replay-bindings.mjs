import assert from 'node:assert/strict';
import {readFile,readdir} from 'node:fs/promises';
import path from 'node:path';
import {bindingCorrection} from '../src/verification-binding.mjs';
import {requirementCatalog} from '../src/public-contract.mjs';

const jobs=process.argv[2];
if(!jobs)throw Error('Supply the archived jobs directory.');
const report={trials:0,verdicts:0,acceptRequests:0,originalCatalog:[],candidateCatalog:[]};
for(const job of (await readdir(jobs)).filter(n=>n.startsWith('tb2-iteration-hld-')).sort()){
  const [trial]=await readdir(path.join(jobs,job));
  const dir=path.join(jobs,job,trial,'agent','live','kz');
  const [journal]=(await readdir(dir)).filter(n=>n.endsWith('.jsonl'));
  const events=(await readFile(path.join(dir,journal),'utf8')).trim().split(/\r?\n/).map(JSON.parse);
  report.trials++;
  let request;
  for(const e of events){
    if(e.event==='role_request' && e.role==='critic')request=e.payload;
    if(e.event!=='critic_review')continue;
    assert.equal(request.stage,'verdict');
    assert.deepEqual(request.actual_check_observations.map(r=>r.evidence_id),e.receipts.map(r=>r.evidence_id));
    report.verdicts++;
    if(e.verdict.decision==='accept')report.acceptRequests++;
    for(const [key,catalog] of [
      ['originalCatalog',request.requirement_catalog],
      ['candidateCatalog',requirementCatalog(request.original_task,{includeProse:true})],
    ]){
      const proposal=bindingCorrection(e.verdict,e.receipts,catalog,request.existing_gaps);
      if(proposal)report[key].push({job,receiptIds:e.receipts.map(r=>r.evidence_id),...proposal});
    }
  }
}
assert.equal(report.trials,20);
console.log(JSON.stringify(report,null,2));
