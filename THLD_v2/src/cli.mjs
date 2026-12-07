#!/usr/bin/env node
import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { Workflow, DEFAULT_POLICY } from './policy.mjs';
import { TerminalSieve } from './filter.mjs';
import { ExplorationKernel } from './runtime.mjs';

async function main() {
  const [command, argument] = process.argv.slice(2);
  if (command === 'check') {
    const workflow = argument ? new Workflow(JSON.parse(await readFile(resolve(argument), 'utf8'))) : new Workflow(DEFAULT_POLICY);
    const sieve = new TerminalSieve();
    const frame = sieve.observe({ tool: 'bash', args: { command: 'pytest -q' }, text: '2 passed in 0.10s', exitCode: 0 });
    const calls = [];
    const kernel = new ExplorationKernel({ task: 'fixture task', workflow, complete: async ({ role }) => {
      calls.push(role);
      if (role === 'planner') return JSON.stringify({ route: { obligation: 'G0', claim: 'fixture is incomplete', test: 'run public fixture', expected: 'public result' }, goalOperations: [] });
      if (role === 'critic') return JSON.stringify({ accept: true, evidence: [frame.evidence], checks: [{ obligation: 'G0', satisfied: true, evidence: [frame.evidence], reason: 'fixture receipt' }] });
      return JSON.stringify({ routeOutcome: 'supported', progress: true, replan: false, reason: 'fixture changed', goalOperations: [] });
    }, vault: sieve.vault, sieve });
    await kernel.beforeStep();
    process.stdout.write(`${JSON.stringify({ ok: true, version: '0.1.2', workflowId: workflow.identity, roles: calls, projectionBytes: Buffer.byteLength(kernel.checkpoint()) })}\n`);
    return;
  }
  process.stderr.write('Usage: thld check [workflow.json]\n');
  process.exitCode = 2;
}

main().catch(error => { process.stderr.write(`${error.stack ?? error}\n`); process.exitCode = 1; });
