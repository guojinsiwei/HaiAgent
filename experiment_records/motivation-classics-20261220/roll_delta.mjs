// Resume a real mini-SWE trajectory without dispatching its commands again.
// The parent owns model calls, command execution, metering and submission.
import {createInterface} from 'node:readline';
import {pathToFileURL} from 'node:url';
import {Delta} from './delta_driver.mjs';
import {requirementCatalog} from './frozen/public-contract.mjs';
import {SEMANTIC_INSTRUCTION} from './frozen/semantic-planner.mjs';

const validScope = s => typeof s === 'string' && /^sha256:[a-f0-9]{64}$/iu.test(s);
const text = s => typeof s === 'string' && s.trim() && !s.includes('\0');
function checkReceipt(result, scope, label) {
  if (!Number.isSafeInteger(result?.returncode) || typeof result.output !== 'string' ||
      !validScope(scope)) throw Error('invalid receipt or scope at ' + label);
}

export class RollDelta extends Delta {
  constructor(goal, scope) {
    if (!text(goal) || !validScope(scope)) throw Error('invalid initial goal or scope');
    super(goal, scope);
    this.criticCatalog = requirementCatalog(goal, {includeProse:true});
  }

  async resume(prefix, ask) {
    if (this.i || !Array.isArray(prefix) || prefix.length < 5)
      throw Error('resume requires a fresh controller and at least five tool receipts');
    for (const [index, step] of prefix.entries()) {
      if (!text(step?.command)) throw Error('invalid command at prefix index ' + index);
      checkReceipt(step.result, step.scopeAfter, 'prefix index ' + index);
    }
    for (const [index, step] of prefix.entries()) {
      const row = this.replay(step.command, step.result, step.scopeAfter);
      this.audit.push({event:'roll_prefix_receipt', index, id:row.id, before:row.before,
        after:row.after, complete:row.complete, exitCode:row.exitCode});
    }

    // Never credit compound commands as qualifying reconnaissance. Schedule one
    // initial plan at the shared boundary only when the frozen trigger is absent.
    let req = this.planning();
    const natural = !!req;
    if (!natural) {
      this.p.state.phase = 'planning';
      this.p.queue('initial', Object.keys(this.s.evidence));
      req = this.planning();
    }
    if (!req) throw Error('initial planning unavailable at resume boundary');
    const accepted = this.acceptPlan(await ask(req));
    this.p.event('roll_initial_plan', {natural, scheduled:!natural, accepted,
      error:accepted ? null : this.p.state.lastError, prefix_tools:prefix.length,
      reconnaissance_count:this.p.state.reconnaissance.length});
  }

  decorate(history) {
    const messages = super.decorate(history);
    // Keep the archived messages byte-for-byte. Only replace the cold-start
    // portion of Delta's newly appended instruction, even on a degraded plan.
    const start = history[0].content.length;
    const tail = messages[0].content.slice(start);
    const end = SEMANTIC_INSTRUCTION.indexOf('On initial planning');
    if (end < 0 || !tail.startsWith('\n' + SEMANTIC_INSTRUCTION))
      throw Error('unexpected frozen solver instruction');
    messages[0].content = history[0].content +
      '\nSemantic route mode is enabled. Prior tool receipts are loaded. Continue from the current workspace without repeating initial reconnaissance.\n' +
      tail.slice(1 + end);
    return messages;
  }

  async before(command, ask) {
    // Preserve the frozen planner and monitor inputs. Only the submission
    // reviewer needs the expanded prose references for SWE issue reports.
    const original = this.catalog;
    this.catalog = this.criticCatalog;
    try { return await super.before(command, ask); }
    finally { this.catalog = original; }
  }
}

async function bridge() {
  const input = createInterface({input:process.stdin, crlfDelay:Infinity});
  const lines = input[Symbol.asyncIterator]();
  const send = obj => process.stdout.write(JSON.stringify(obj) + '\n');
  let d, op, role;
  const ask = async req => {
    role = req.role;
    d.s.usage.requests++;
    send({kind:'ask', ...req});
    const line = await lines.next();
    if (line.done) throw Error('missing role reply');
    const reply = JSON.parse(line.value)?.reply;
    if (typeof reply !== 'string') throw Error('expected a textual role reply');
    role = null;
    return reply;
  };
  try {
    while (true) {
      const line = await lines.next();
      if (line.done) break;
      op = 'decode';
      const m = JSON.parse(line.value);
      op = m?.op;
      let result = {};
      if (op === 'init') {
        if (d) throw Error('duplicate init');
        d = new RollDelta(m.goal, m.scope);
        await d.resume(m.prefix, ask);
      } else if (!d) throw Error('init required');
      else if (op === 'observe') {
        if (!d.current) throw Error('observe without an allowed command');
        checkReceipt(m.result, m.scope, 'observe');
        result.id = d.observe(d.current, m.result, m.scope).id;
        d.current = null;
      } else if (d.current) throw Error('missing receipt for prior command');
      else if (op === 'turn') {
        if (!Array.isArray(m.messages) || typeof m.messages[0]?.content !== 'string')
          throw Error('missing solver history');
        await d.review(ask);
        d.s.usage.requests++;
        result.messages = d.decorate(m.messages);
      } else if (op === 'before') {
        if (!text(m.command)) throw Error('invalid command');
        d.patch = m.patch;
        result = await d.before(m.command, ask);
      } else throw Error('unknown bridge operation');
      send({kind:'result', ...result, events:d.events(), phase:d.p.state.phase, active:d.p.state.active});
    }
  } catch (err) {
    // No synthetic result on RPC errors. The Python driver treats EOF as a
    // fault and preserves this diagnostic even if a role call was interrupted.
    console.error(JSON.stringify({event:'roll_driver_error', op, role, error:err.message,
      events:d?.events() ?? []}));
    process.exitCode = 1;
  } finally {
    input.close();
    process.stdin.pause();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await bridge();
