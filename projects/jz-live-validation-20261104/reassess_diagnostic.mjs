import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';
import {assess} from './runtime-r6/lib/registry.mjs';
const root=path.dirname(fileURLToPath(import.meta.url));
const state=JSON.parse(fs.readFileSync(path.join(root,'registry-r5/experience-store.json')));
const original=Object.values(state.reports).find(r=>r.report.candidate_id==='ba215c4ae23cc5e68e35cb77acc8a0ed011b5feb23e7cd017d19fd69e8c246f2');
if(!original)throw Error('missing original report');
const verdict=assess(state,original.report);
const result={purpose:'diagnose original execution evidence with corrected task-input reader; no publication or state mutation',
 original_report_id:original.id,original_reasons:original.reasons,corrected_verdict:verdict};
fs.writeFileSync(path.join(root,'publication-diagnostic-r6.json'),JSON.stringify(result,null,2));
console.log(JSON.stringify(result));
