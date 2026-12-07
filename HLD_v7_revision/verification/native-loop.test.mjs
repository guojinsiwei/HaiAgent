// Offline integration for the normal V7 DSH entry. Only the model is scripted.
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, readFile, readdir, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { Context } from '@deepseek-ai/cordis';
import LlmRuntime, { LlmAdapter, createUserMessage } from '@deepseek-ai/dsh-llm';
import SessionStore from '@deepseek-ai/dsh-session';
import SessionProjections from '@deepseek-ai/dsh-session-projection';
import AgentRegistry from '@deepseek-ai/dsh-agent';
import AgentLoop from '@deepseek-ai/dsh-agent-loop';
import SystemPrompt from '@deepseek-ai/dsh-system-prompt';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import LocalSubprocess from '@deepseek-ai/dsh-subprocess-local';
import LocalBash from '@deepseek-ai/dsh-bash-local';
import * as ShellEnv from '@deepseek-ai/dsh-shell-env';
import * as BashTool from '@deepseek-ai/dsh-tool-bash';
const previous = process.env.HLD_TEST_PREVIOUS === '1';
const candidate = previous ? await import('../../HLD_v7_recovery/src/plugin.mjs') : await import('../src/plugin.mjs');

class LocalTestBash extends LocalBash {
  async execute(spec) {
    const binary = process.platform === 'win32' ? 'C:/Program Files/Git/bin/bash.exe' : '/bin/bash';
    return this.executeArgv(spec, [binary, '-c', spec.command]);
  }
}

const probe = 'node inspect.cjs';
const correction = 'node merge.cjs';
const validation = 'node verify.cjs';
const commands = [probe, probe, probe, probe, probe, correction, validation];

class ScriptedSolver extends LlmAdapter {
  requests = [];
  async resolveModel(provider, model) { return { provider, id: model, name: model }; }
  async *stream(options) {
    assert.ok(!options.sessionId.includes(':kz:'), 'Unexpected auxiliary model request');
    const step = this.requests.length;
    this.requests.push(options);
    assert.ok(step <= commands.length, 'Unexpected additional Solver step');
    const command = commands[step];
    const block = command
      ? { type: 'tool-call', id: `native-step-${step + 1}`, name: 'bash',
          arguments: JSON.stringify({ command, description: 'Inspect or update the local fixture records.' }) }
      : { type: 'text', text: 'Completed the fixture after checking the records.' };
    yield { type: 'block-start', index: 0, blockType: block.type };
    if (command) yield { type: 'tool-call-delta', index: 0, id: block.id, name: block.name, argumentsDelta: block.arguments };
    else yield { type: 'text-delta', index: 0, text: block.text };
    yield { type: 'block-end', index: 0, block };
    yield { type: 'usage', usage: { inputTokens: 10, outputTokens: 5 } };
    yield { type: 'finish', reason: { kind: command ? 'tool-calls' : 'stop' } };
  }
}

test('official DSH Solver gets one recovery notice and one denial, can still repair and verify the real file', { timeout: 45000 }, async t => {
  const base = await mkdtemp(path.join(tmpdir(), 'hld-v7-outcome-'));
  const workspace = path.join(base, 'task'), auditDir = path.join(base, 'audit');
  await mkdir(workspace);
  const files = {
    'records.json': '[1,2,3,4,5]',
    'delta.json': '[6,7,8,9,10,11]',
    'inspect.cjs': 'const a=require("./records.json");console.log("Stored record count:", a.length);console.log("The current persisted sequence is", JSON.stringify(a));',
    'merge.cjs': 'const a=require("./records.json"),b=require("./delta.json");require("fs").writeFileSync("records.json",JSON.stringify([...a,...b]));',
    'verify.cjs': 'const a=require("./records.json"),assert=require("assert/strict");assert.deepEqual(a,Array.from({length:11},(_,i)=>i+1));console.log("Verified 11 persisted records in ascending order.");',
  };
  for (const [name, content] of Object.entries(files)) await writeFile(path.join(workspace, name), content);
  const ctx = new Context();
  t.after(() => ctx.fiber.dispose());
  for (const plugin of [LlmRuntime, SessionStore, SessionProjections, AgentRegistry]) await ctx.plugin(plugin);
  await ctx.plugin(SystemPrompt, {});
  await ctx.plugin(ToolRuntime, { mode: 'native' });
  await ctx.plugin(LocalSubprocess);
  await ctx.plugin(LocalTestBash, { cwd: workspace, timeoutMs: 5000, maxTimeoutMs: 8000, maxOutputBytes: 65536 });
  await ctx.plugin(ShellEnv, { dshHome: path.join(base, 'dsh') });
  await ctx.plugin(BashTool, { enableRunInBackground: false, promoteOnTimeout: false });
  await ctx.plugin(candidate, {
    workspace, auditDir, full: true, monitorEnabled: false, criticEnabled: false,
    semanticPlannerEnabled: false, explorationEnabled: false, shellReceipts: true,
  });
  await ctx.plugin(AgentLoop, { agents: [], maxParallelToolCalls: 1 });
  const solver = new ScriptedSolver();
  ctx.llm.registerAdapter(['offline-fixture'], solver);
  const agent = await ctx.agentLoop.create('outcome-smoke', { provider: 'offline-fixture', model: 'scripted' }, { cwd: workspace });
  const idle = new Promise(resolve => {
    const off = ctx.on('agent/status', update => {
      if (update.agent === agent && update.status === 'idle') { off(); resolve(); }
    });
  });
  agent.followup(createUserMessage({
    content: [{ type: 'text', text: 'Merge all records from delta.json into records.json and verify the saved sequence contains integers 1 through 11.' }],
    source: { kind: 'user' },
  }));
  await idle;

  const filesInAudit = await readdir(auditDir);
  const raw = await readFile(path.join(auditDir, filesInAudit.find(f => f.endsWith('.jsonl'))), 'utf8');
  const events = raw.trim().split('\n').map(line => JSON.parse(line));
  const receipts = events.filter(e => e.event === 'outcome').map(e => e.evidence);
  const denials = events.filter(e => e.event === 'gate' && !e.decision.allowed);
  assert.equal(solver.requests.length, commands.length + 1);
  assert.deepEqual(receipts.map(r => r.callId), [1,2,3,5,6,7].map(n => `native-step-${n}`));
  assert.ok(receipts.every(r => r.complete && r.executed && r.exitCode === 0));
  assert.ok(receipts.slice(0, 4).every(r => r.command === probe && r.stdout.includes('Stored record count: 5')));
  assert.deepEqual(denials.map(e => [e.callId, e.decision.reason]), [['native-step-4','unchanged_result_retry']]);
  assert.equal(receipts.at(-1).command, validation);
  assert.equal(receipts.at(-1).stdout.trim(), 'Verified 11 persisted records in ascending order.');
  assert.deepEqual(JSON.parse(await readFile(path.join(workspace,'records.json'),'utf8')), Array.from({length:11}, (_,i)=>i+1));

  const notices = messages => messages.filter(m => m.source?.kind === 'kz-outcome-recovery');
  const visible = solver.requests.map(r => notices(r.messages));
  assert.ok(visible.slice(0,3).every(items => items.length === 0));
  assert.ok(visible.slice(3).every(items => items.length === 1), 'One durable notice remains visible without duplication');
  const notice = visible[3][0];
  assert.match(JSON.stringify(notice.content), /E1/);
  assert.match(JSON.stringify(notice.content), /E3/);
  assert.ok(visible.slice(3).every(([m]) => m.id === notice.id));
  const receipt = {
    // Count model-facing text, excluding source metadata and the scripted
    // provider's artificial usage counters.
    input_text_chars: solver.requests.map(r => r.messages.reduce((sum,m) =>
      sum + m.content.reduce((n,block) => n + (block.text?.length ?? 0),0),0)),
    passed: true, runtime: '@deepseek-ai/dsh@0.2.0-rc.2', model: 'scripted offline', remote_model_calls: 0,
    native_calls_executed: receipts.length, denied_call: denials[0].callId,
    notice_count: 1, solver_steps: solver.requests.length, final_count: 11,
    commands_executed: receipts.map(r => ({call_id:r.callId, command:r.command, exit_code:r.exitCode, evidence:r.id})),
    scope: 'Real native DSH Solver/Bash integration in a local fixture. Fixed Solver choices exercise the denial and forward-progress boundary.',
  };
  await writeFile(new URL(previous ? 'native-loop-previous.json' : 'native-loop-receipt.json', import.meta.url), JSON.stringify(receipt, null, 2)+'\n');
});
