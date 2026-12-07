import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {gunzipSync} from 'node:zlib';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';
import {artifactFingerprint,recordArtifactStates} from '../src/artifacts.mjs';
import {progressView} from '../src/progress.mjs';
import {repairSourceTarget,sourceExcerpt} from '../src/repair-source.mjs';

const read = name => readFileSync(new URL('fixtures/'+name,import.meta.url));
export const fixture = JSON.parse(read('repair-source-e233.json'));
const {rows} = JSON.parse(gunzipSync(read('paired-prefix-receipts.json.gz')));

export function replaySourceCutoff() {
  const task = new FullTask({workspace:'/app',semanticPlannerEnabled:true}), policy = new Policy();
  const state = task.state;
  state.taskGoal = fixture.task;
  recordArtifactStates(state,{'image.c':fixture.initial});
  for (const row of structuredClone(rows.filter(r=>['E231','E232','E233'].includes(r.id)))) {
    const call = {name:row.tool,callId:row.callId,arguments:{command:row.command}};
    state.evidenceNext = Number(row.id.slice(1));
    task.planner.dispatch(call);
    task.observe(call,row,row.before,row.after,row.dependenciesBefore,row.dependenciesAfter,policy,row.id);
    recordArtifactStates(state,row.dependenciesAfter);
  }
  progressView(state,task.config,state.dependencies,'/app');
  const bytes=Buffer.from(fixture.content);
  if (artifactFingerprint(bytes,fixture.mode) !== fixture.version) throw new Error('Fixture differs from observed source');
  const excerpt = sourceExcerpt(repairSourceTarget(state),bytes);
  if (!excerpt || excerpt.version!==fixture.version) throw new Error('Unable to verify historical source at E233');
  state.repairSource = excerpt;
  return {task,policy};
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href===import.meta.url) {
  const {task,policy}=replaySourceCutoff();
  console.log(JSON.stringify(task.panel(policy).result.repair_source,null,2));
}
