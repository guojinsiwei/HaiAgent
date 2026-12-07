import { mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { LlmAdapter } from '@deepseek-ai/dsh-llm';
import { runTask } from '../src/dsh.mjs';

// Only model responses are fixtures. Controller, filter, DSH loop, shell,
// persistence and accounting all run through their production paths.
export class OfflineAdapter extends LlmAdapter {
  solverCalls = 0;
  async *stream(options) {
    let block;
    if (options.system) {
      const input = JSON.parse(options.messages[0].content[0].text);
      if (input.contract.includes('"route"')) {
        block = { type: 'text', text: JSON.stringify({ route: 'Run a native shell arithmetic check and inspect its exit status.', checks: ['The command prints THLD_CHECK_42 and exits zero.'], candidates: [{route:'Run a native shell arithmetic check and inspect its exit status.',progress:'Expected arithmetic result.',abandon:'Arithmetic differs.',score:1,reason:'Direct task check.'},{route:'Use an independent arithmetic implementation.',progress:'Same result independently.',abandon:'Unavailable interpreter.',score:0.5,reason:'Additional setup.'}] }) };
      } else if (input.contract.includes('"complete"')) {
        const id = input.context.match(/"id":"([a-f0-9]{64})"/)?.[1];
        block = { type: 'text', text: JSON.stringify({ complete: Boolean(id), evidence: id ? [id] : [], reason: 'The real shell output contains the check marker and successful status.' }) };
      } else block = { type: 'text', text: JSON.stringify({ replan: false, reason: 'The command has produced the expected check marker.' }) };
    } else if (++this.solverCalls <= 2) {
      const win = process.platform === 'win32';
      block = { type: 'tool-call', id: `offline-check-${this.solverCalls}`, name: win ? 'pwsh' : 'bash', arguments: JSON.stringify({
        description: 'Verify arithmetic in the native shell',
        command: this.solverCalls===1 ? (win ? "Get-Location" : "pwd") : win ? "if ((6 * 7) -ne 42) { exit 1 }; Write-Output 'THLD_CHECK_42'" : "test $((6 * 7)) -eq 42 && printf THLD_CHECK_42"
      }) };
    } else block = { type: 'text', text: 'Arithmetic check completed with THLD_CHECK_42.' };
    yield { type: 'block-start', index: 0, blockType: block.type };
    yield { type: 'block-end', index: 0, block };
    // Fixture counters only: this demo performs zero external model calls.
    yield { type: 'usage', usage: { inputTokens: 20, outputTokens: 10 } };
    yield { type: 'finish', reason: { kind: block.type === 'tool-call' ? 'tool-calls' : 'stop' } };
  }
}

export async function runOfflineDemo(directory) {
  directory ??= await mkdtemp(join(tmpdir(), 'thld-offline-'));
  return runTask({ task: 'Use the shell to verify that 6 times 7 is 42, print THLD_CHECK_42, and check the exit status.',
    directory, cwd: directory, model: { provider: 'offline', model: 'fixture' }, adapter: new OfflineAdapter() });
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const directory = await mkdtemp(join(tmpdir(), 'thld-offline-'));
  const result = await runOfflineDemo(directory);
  console.log(JSON.stringify({ ...result, directory, externalModelCalls: 0, usageSource: 'synthetic fixture counters' }, null, 2));
  if (result.status !== 'completed') process.exitCode = 1;
}
