import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {digest} from '../src/policy.mjs';

// Keep the deployment and selection criteria immutable across generations.
const hash=file=>createHash('sha256').update(readFileSync(new URL('../'+file,import.meta.url))).digest('hex');
export const workerId=digest(['host/solver.mjs','infra/responses.mjs','infra/stream.mjs',
  'profiles/tb2-gpt.json','profiles/v2.json','package.json'].map(hash));
export const protocolId=()=>digest([workerId,...['run_job.py','datasets/build.py','datasets/host.py',
  'datasets/grading.py','datasets/grade_audit.py','deployment/launch.py','deployment/reviewer.py','deployment/gate.py',
  'deployment/worker.mjs','deployment/route.yml','deployment/prep.gitconfig',
  'evolution/protocol.mjs','evolution/check.mjs','evolution/study.mjs','evolution/loop.mjs',
  'evolution/cli.mjs','evolution/receipts.mjs'].map(hash)]);
