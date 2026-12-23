import {readFileSync,writeFileSync} from 'node:fs';
import {fit} from '../../Delta_R5/evolution/fit.mjs';
import {digest} from '../src/policy.mjs';

// Leave the original paired optimization and labels untouched. R5.1 introduces
// an online decision interval, not a newly measured reward on old trajectories.
const train=JSON.parse(readFileSync(new URL('../../Delta_R5/records/forks.json',import.meta.url)));
const parent=fit(train).policy;
const spec={version:2,parent:parent.id,rule:parent.rule,block:4};
const policy={...spec,id:digest(spec)};
writeFileSync(new URL('../src/route-policy.mjs',import.meta.url),
  '// Reproduce with node evolution/seed.mjs\nexport const policy=Object.freeze('+JSON.stringify(policy)+');\n');
console.log(policy);
