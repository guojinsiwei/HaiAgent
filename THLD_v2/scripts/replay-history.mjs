import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { resolve, join } from 'node:path';
import { TerminalSieve, EvidenceVault, actionIdentity, mutatesWorkspace, mutationReason, canonicalCommand, cleanText } from '../src/filter.mjs';
import { ArtifactLedger, HypothesisLedger, inferArtifactKeys } from '../src/memory.mjs';

const project = resolve(new URL('..', import.meta.url).pathname.replace(/^\/(.:\/)/, '$1'));
const workspace = resolve(project, '..');
const inputs = process.argv.slice(2).length ? process.argv.slice(2).map(resolve) : [
  resolve(workspace, 'T-HLD/maintenance/20261201-v05-root-cause/deep-new.json')
];

const report = { schema: 1, at: new Date().toISOString(), mode: 'offline receipts only; no command execution; no model calls', sources: [], trajectories: [], totals: {} };
const mutationCommands = new Map(), mutationReasons = new Map(), deniedCommands = new Map();
for (const source of inputs) {
  const document = JSON.parse(await readFile(source, 'utf8'));
  if (!Array.isArray(document.trajectories)) throw new Error(`invalid trajectory export ${source}`);
  report.sources.push({ path: source, trajectories: document.trajectories.length, exportErrors: document.errors?.length ?? 0 });
  for (const trajectory of document.trajectories) {
    const vault = new EvidenceVault();
    const sieve = new TerminalSieve({ vault });
    const artifacts = new ArtifactLedger();
    const hypotheses = new HypothesisLedger();
    const exact = new Map(), worldsByAction = new Map();
    let admitted = 0, denied = 0, mutations = 0, changedWorldRepeats = 0, uninformative = 0;
    const lastFacts = new Map();
    for (const step of trajectory.steps ?? []) {
      const cwd = step.cwd ?? '/app';
      const action = actionIdentity(step.tool, step.args, cwd);
      exact.set(action, (exact.get(action) ?? 0) + 1);
      const world = artifacts.worldKey();
      const seenWorlds = worldsByAction.get(action) ?? new Set();
      if (seenWorlds.size && !seenWorlds.has(world)) changedWorldRepeats++;
      seenWorlds.add(world); worldsByAction.set(action, seenWorlds);
      const asynchronous = /\b(?:sleep|tail\s+-f|watch|jobs|ps|curl|wget)\b/i.test(String(step.args?.command ?? ''));
      const decision = hypotheses.admit(action, world, { asynchronous, maxRepeats: 2 });
      const commandClass = cleanText(canonicalCommand(step.args?.command ?? step.args?.cmd ?? step.tool)).slice(0, 240);
      if (!decision.allow) { denied++; deniedCommands.set(commandClass, (deniedCommands.get(commandClass) ?? 0) + 1); continue; }
      admitted++;
      const frame = sieve.observe({ tool: step.tool, args: step.args, cwd, text: step.text, isError: step.isError, exitCode: step.exitCode, timedOut: step.timedOut });
      const informative = lastFacts.get(action) !== frame.factDigest;
      lastFacts.set(action, frame.factDigest);
      if (!informative) uninformative++;
      const keys = inferArtifactKeys(step.tool, step.args, frame);
      if (frame.mutating && frame.facts.outcome === 'ok') {
        mutations++;
        mutationCommands.set(commandClass, (mutationCommands.get(commandClass) ?? 0) + 1);
        const reason = mutationReason(step.tool, step.args);
        mutationReasons.set(reason, (mutationReasons.get(reason) ?? 0) + 1);
        artifacts.noteCandidate(keys.length ? keys : [`workspace:${cwd}`], frame.evidence, `${action}:${frame.factDigest}`);
      } else if (!frame.mutating && frame.facts.outcome !== 'timeout') artifacts.confirm(keys, frame.evidence);
      hypotheses.record({ action, world, evidence: frame.evidence, informative, outcome: frame.facts.outcome === 'timeout' ? 'uncertain' : 'observed' });
    }
    const repeats = [...exact.values()].filter(count => count > 1).reduce((sum, count) => sum + count - 1, 0);
    const top = [...exact.entries()].sort((a, b) => b[1] - a[1]).slice(0, 5).map(([action, count]) => ({ action, count }));
    report.trajectories.push({ source: trajectory.source, sessionId: trajectory.session_id, steps: trajectory.steps?.length ?? 0,
      admitted, denied, mutations, exactRepeatExcess: repeats, changedWorldRepeats, uninformative, top });
  }
}
report.totals = report.trajectories.reduce((sum, row) => {
  for (const key of ['steps', 'admitted', 'denied', 'mutations', 'exactRepeatExcess', 'changedWorldRepeats', 'uninformative']) sum[key] = (sum[key] ?? 0) + row[key];
  return sum;
}, { trajectories: report.trajectories.length, paidModelCalls: 0, executedCommands: 0 });
const top = values => [...values.entries()].sort((a, b) => b[1] - a[1]).slice(0, 20).map(([command, count]) => ({ command, count }));
report.classificationAudit = { mutationReasons: top(mutationReasons), topMutations: top(mutationCommands), topDenied: top(deniedCommands) };
await mkdir(join(project, 'verification'), { recursive: true });
await writeFile(join(project, 'verification/history-replay.json'), JSON.stringify(report, null, 2));
process.stdout.write(`${JSON.stringify(report.totals)}\n`);
