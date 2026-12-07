/**
 * Zero-model learning demonstration. These are synthetic fixtures, not benchmark
 * results. The real Controller/filter execute, but reasoning replies and official
 * grades are fixtures. Token numbers are character-based fixture estimates, never
 * provider usage. There is no shell execution, network request or monetary charge.
 *
 * node examples/learning.mjs ./runs/learning-demo
 * Run the same command again to exercise checkpoint resume without repeat work.
 */
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve, join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { defaultPolicy, policyId } from '../src/policy.mjs';
import { Controller } from '../src/core.mjs';
import { evolve } from '../src/evolution.mjs';

const conditionsId = 'SYNTHETIC-transcript-v1-characters-divided-by-four-NOT-provider-tokens';
const fixtureUsage = text => ({ inputTokens: Math.ceil(text.length / 4), outputTokens: 32, cost: 0 });

/** CLI drivers can import this factory and call evolve(createLearningOptions(out)). */
export function createLearningOptions(out = './runs/learning-demo') {
  const directory = resolve(out);
  const parent = defaultPolicy();
  const training = [{
    runId: 'SYNTHETIC-training-receipt-v1', taskId: 'SYNTHETIC-train-1', split: 'train',
    policyId: policyId(parent), conditionsId, score: 1, officialSuccess: true, complete: true, cleaned: true,
    activated: true, status: 'completed', usage: fixtureUsage('synthetic training receipt'),
    evidence: [{ kind: 'synthetic_observation', detail: 'Many unique routine log lines precede a concise final check result.' }],
  }];
  return {
    parent, training, out: directory,
    validation: [1, 2].map(i => ({ taskId: `SYNTHETIC-validation-${i}`, conditionsId })),
    testIds: ['SYNTHETIC-test-unread'], limits: { maxTokens: 100000, maxCost: 1 },
    async propose({ parent: base, experience }) {
      const policy = structuredClone(base);
      policy.filter.maxChars = 3000;
      return { policy,
        hypothesis: 'A smaller deterministic output view reduces repeated log exposure while preserving final verification and raw retrieval.',
        usage: fixtureUsage(JSON.stringify(experience)), synthetic: true };
    },
    async evaluate({ taskId, split, policy, conditionsId: conditions, requestId, budget }) {
      const runDirectory = join(directory, 'fixtures', requestId);
      await mkdir(runDirectory, { recursive: true });
      const usage = { inputTokens: 0, outputTokens: 0, cost: 0 };
      let controller;
      controller = new Controller({
        task: 'Read the synthetic transcript and confirm that its final verification result reports 3 passed and 0 failed.',
        policy, directory: runDirectory,
        async complete({ role, system, prompt }) {
          const answer = role === 'planner'
            ? { route: 'Inspect the transcript and its final verification summary.', checks: ['Final summary states 3 passed and 0 failed.'], candidates: [{route:'Inspect the transcript and its final verification summary.',progress:'Verification summary found.',abandon:'No summary exists.',score:1,reason:'Direct check.'},{route:'Read the entire transcript.',progress:'All records checked.',abandon:'Exceeds budget.',score:0.5,reason:'More expensive.'}] }
            : role === 'monitor' ? { replan: false, reason: 'The fixture contains a final check result.' }
              : { complete: true, evidence: [...controller.context().shown], reason: 'The shown fixture summary reports 3 passed and 0 failed.' };
          const reply = JSON.stringify(answer);
          const input = Math.ceil((system.length + prompt.length) / 4), output = Math.ceil(reply.length / 4);
          if (usage.inputTokens + usage.outputTokens + input + output > budget.maxTokens) throw new Error('Synthetic budget exhausted');
          usage.inputTokens += input; usage.outputTokens += output;
          return reply;
        },
      });
      await controller.beforeStep();
      const transcript = Array.from({ length: 1800 }, (_, i) => `fixture object ${i}: checked generated record ${i * 7}`).join('\n')
        + '\nVerification: 3 passed, 0 failed.\n';
      await controller.observe({ id: 'fixture-transcript-1', tool: 'fixture', args: {}, text: transcript, exitCode: 0 });
      await controller.observe({id:'fixture-schema',tool:'fixture',args:{schema:true},text:'Schema permits the final verification summary.',exitCode:0});
      await controller.beforeStep();
      await controller.beforeFinish();
      const events = (await readFile(join(runDirectory, 'events.jsonl'), 'utf8')).trim().split('\n').map(JSON.parse);
      const result = { runId: requestId, taskId, split, policyId: policyId(policy), conditionsId: conditions,
        score: 1, officialSuccess: true, complete: true, cleaned: true, status: controller.status.state,
        activated: events.some(e => e.type === 'policy_activated' && e.policyId === policyId(policy)),
        usage, synthetic: true, note: 'Fixture grade and estimated token counts; no benchmark or provider was called.' };
      await writeFile(join(runDirectory, 'trial.json'), JSON.stringify(result, null, 2) + '\n');
      return result;
    },
  };
}

export default createLearningOptions;

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const options = createLearningOptions(process.argv[2]);
  const result = await evolve(options);
  console.log(JSON.stringify({ demonstration: 'SYNTHETIC, zero model calls, no benchmark score',
    out: options.out, selectedPolicyId: result.policyId, review: result.review,
    fixtureUsage: result.learningUsage }, null, 2));
}
