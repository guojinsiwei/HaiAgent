"""Two isolated DSH jobs using a local-only Responses fixture and no task grades."""
import contextlib
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import uuid

from boot10 import setup
import engine
from delta2_evo.datasets import host
from delta2_evo.deployment.gate import MODEL, ledger_usage
from delta2_evo.verification import critic_fixture as mock
from fixture import FILES, plan, read_item

PROGRAM = {'rules': [{'when': [condition], 'steps': ['propose', 'switch', 'execute_2']}
                     for condition in ('repeat', 'stalled')]}
PROPOSAL = dict(hypothesis='Custom list subclasses invert truthiness',
                mechanism='Inspect overridden boolean conversion and construct a subclass check',
                target='CustomList.__bool__', steps=['Read subclass.txt', 'Check boolean conversion'],
                progress_signal='The custom subclass returns the intended result',
                abandon_when='Public examples require plain lists only', evidence_ids=[],
                reason='Resolve input type ambiguity with a distinct experiment', viable=True)
READS = ['sample.py', 'edge.txt', 'ordinary.txt', 'cases.txt', 'case1.txt',
         'case2.txt', 'case3.txt', 'cases.txt', 'case4.txt', 'case5.txt', 'case6.txt']


def frames(item):
    response = dict(id='resp_'+uuid.uuid4().hex, model=MODEL)
    yield dict(type='response.created', response=response)
    if item.get('type') == 'function_call':
        yield dict(type='response.output_item.added', output_index=0,
                   item=dict(item, arguments='', status='in_progress'))
        yield dict(type='response.function_call_arguments.delta', output_index=0,
                   item_id=item['id'], delta=item['arguments'])
        yield dict(type='response.function_call_arguments.done', output_index=0,
                   item_id=item['id'], arguments=item['arguments'])
    else:
        part = dict(type='output_text', text=json.dumps(item), annotations=[])
        item = dict(type='message', role='assistant', status='completed',
                    id='msg_'+uuid.uuid4().hex, content=[part])
        yield dict(type='response.output_item.added', output_index=0,
                   item=dict(item, content=[], status='in_progress'))
        yield dict(type='response.content_part.added', output_index=0, content_index=0,
                   part=dict(part, text=''))
        yield dict(type='response.output_text.delta', output_index=0, content_index=0, delta=part['text'])
    yield dict(type='response.output_item.done', output_index=0, item=item)
    yield dict(type='response.completed', response=dict(response, status='completed', output=[item],
               usage=dict(input_tokens=20, output_tokens=2, total_tokens=22)))


def journal(a):
    return engine.lines(next((a/'kz').glob('*.jsonl')))


@contextlib.contextmanager
def local_only(job, policy, out, offline):
    pending = {}
    sent = []

    def record(event, lease, **data):
        with (out/'host-ledger.jsonl').open('a') as f:
            print(json.dumps(dict(fixture=True, peer='192.0.2.1', lease=lease, event=event, **data)), file=f)

    class Handler(mock.Fixture):
        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers['content-length'])))
            if self.path == '/settle':
                lease = req['lease']
                if pending.pop(lease) != req['usage']:
                    return self.send_error(409)
                record('settled', lease, usage=req['usage'])
                self.send_response(200)
                return self.end_headers()
            if self.path != '/model' or req['model'] != MODEL:
                return self.send_error(409)
            lease = self.headers['X-Lease']
            role, = [e['role'] for e in engine.lines(out/'provider-events.jsonl')
                     if e['event'] == 'request' and e['lease'] == lease]
            rows = journal(out)
            commit = next((e for e in rows if e['event'] == 'evo_committed'), None)
            acts = [e for e in rows if e['event'] == 'outcome' and e.get('evidence')]
            chosen = [e for e in acts if commit and e['evidence'].get('semanticRoute') == commit['to']]
            done = len(chosen) >= 2 if job['policy']['workflow'] else len(acts) >= 10
            if done or len(sent) >= 24:
                engine.save(out/'fixture-stop.json', dict(paid_requests=0, roles=sent, done=done))
                return self.send_error(403, 'End of fixture')
            if role == 'solver':
                i = sent.count('solver')
                name = ('subclass.txt' if not chosen else 'boolean.txt') if commit else READS[i % len(READS)]
                item = read_item(req, name)
            elif role == 'semantic_planner':
                payload = next((e.get('payload', {}) for e in reversed(rows)
                                if e['event'] == 'role_request' and e['role'] == role), {})
                proposal = payload.get('operation') == 'propose'
                item = PROPOSAL if proposal else plan()
                if proposal:
                    engine.save(out/'fixture-proposed.json', dict(lease=lease, operation='propose'))
            else:
                item = dict(verdict='uncertain', evidence_ids=['E1'], memories=[],
                            reason='Read-only inspection', next_check='Test the public example')
            sent.append(role)
            events = list(frames(item))
            final = events[-1]['response']
            pending[lease] = ledger_usage(final['usage'])
            record('reserved', lease, model=MODEL)
            record('headers', lease, status=200)
            record('terminal', lease, model=MODEL, response_id=final['id'], usage=pending[lease])
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.end_headers()
            for e in events:
                self.wfile.write(('data: '+json.dumps(e)+'\n\n').encode())

    with patch.object(mock, 'Fixture', Handler):
        with mock.local(job, policy, out, offline, correct=True, repair=False) as d:
            yield d
    engine.check(not pending, 'unsettled mock request')


def main():
    os.umask(0o077)
    setup()
    image = host.image_id(sys.argv[1] if len(sys.argv) > 1 else
                          'sha256:6112d59c04a680cef9a3f444671691279c48c5edde8c06b87574ee69de76b1e5')
    root = Path(tempfile.mkdtemp(prefix='offline-evo10-', dir=engine.ROOT))
    print('OFFLINE_ONLY', root, flush=True)
    row = dict(id='swegym:fixture__fixture-1', benchmark='swegym', group='fixture', split='train')
    histories = {}
    for label, program in (('native', None), ('workflow', PROGRAM)):
        exp = engine.digest(['fixture10', root.name, label])
        job = engine.make(row, 'parent', exp, {'workflow': program})
        work, audit = root/label/'work', root/label/'audit'
        work.mkdir(parents=True)
        audit.mkdir()
        for name in {*READS, 'subclass.txt', 'boolean.txt'}:
            (work/name).write_text(FILES.get(name, 'Public example '+name+'\n'))
        (work/'EVO_TASK.md').write_text('The function sample.call must return empty for an empty list and present otherwise.')
        engine.save(audit/'fixture-only.json', dict(paid_requests=0, job=job))

        def run(spec):
            try:
                engine.invoke(job, spec, audit, test_gate=local_only)
            except RuntimeError as e:
                if str(e) != 'provider or time limit stop' or not (audit/'fixture-stop.json').exists():
                    raise
            return True

        host.invoke(run, job, image, ['--network', 'none', *host.bind(work, '/testbed', False)], '/testbed')
        rows = journal(audit)
        events = [e['event'] for e in rows]
        commits = [e for e in rows if e['event'] == 'evo_committed']
        engine.check('semantic_plan_accepted' in events, 'initial plan rejected')
        acts = [e['evidence'] for e in rows if e['event'] == 'outcome' and e.get('evidence')]
        histories[label] = [e['command'] for e in acts]
        if program is None:
            engine.check(not commits and not (audit/'fixture-proposed.json').exists(), 'workflow leaked into native')
        else:
            engine.check((audit/'fixture-proposed.json').exists(), 'no independent proposal request')
            check, = commits
            after = rows[rows.index(check)+1:]
            receipts = [e['evidence'] for e in after if e['event']=='outcome' and e.get('evidence')]
            engine.check(check['to'] == 'D3' and len(receipts) >= 2 and all(
                e['executed'] and e.get('semanticRoute') == check['to'] for e in receipts[:2]), 'no D3 execution')
            before = len(acts)-len(receipts)
            engine.check(before >= 7 and histories[label][:before] == histories['native'][:before] and
                         histories[label][before] != histories['native'][before], 'incorrect fork')
        engine.check(engine.read(audit/'fixture-stop.json')['done'], 'fixture step bound reached')
        print('VERIFIED', label, len(acts), [c['to'] for c in commits], flush=True)
    print('OFFLINE_EVO10_OK', root, flush=True)


if __name__ == '__main__':
    main()
