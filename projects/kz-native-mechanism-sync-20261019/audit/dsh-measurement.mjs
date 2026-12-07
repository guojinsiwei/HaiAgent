import fs from 'node:fs';
import {validateMeasurement,measure} from '../../kz-dsh-exploration-v2-20261018/candidate/src/exploration-measurement.mjs';
const cases=JSON.parse(fs.readFileSync(new URL('./measurement-cases.json',import.meta.url)));
fs.writeFileSync(new URL('./dsh-measurement-results.json',import.meta.url),JSON.stringify(cases.map(c=>measure(validateMeasurement(c.experiment),c.out,c.usable)),null,2));
