// Offline counterfactual diagnostic. No shell calls or model access.
import { readFileSync } from "node:fs";
import { reconnaissanceAction } from "./frozen/semantic-planner.mjs";
const rows = JSON.parse(readFileSync(0,"utf8"));
const seen = new Set();
const results = {};
for (const {command, blind} of rows) {
  if (seen.has(blind)) throw Error("Duplicate proposal id");
  seen.add(blind);
  results[blind]=Boolean(command && reconnaissanceAction({name:"bash",arguments:{command}}));
}
process.stdout.write(JSON.stringify(results));
