"""Offline prefix integration on real DSH. No model, official grade or training input."""
import contextlib
import json
import os
from pathlib import Path
import sys
import tempfile
import uuid
from unittest.mock import patch

from delta2_evo.verification import critic_fixture as mock
from delta2_evo.datasets import host
from delta2_evo.deployment.gate import MODEL, ledger_usage
import engine

FILES = {
    'sample.py': 'def call(values): return "present" if values else "empty"\n',
    'edge.txt': 'No members means empty.\n',
    'ordinary.txt': 'One member means present.\n',
    'cases.txt': 'Compare [] with [1].\n',
}


def plan():
    def route(hypothesis, mechanism, score):
        return dict(hypothesis=hypothesis, mechanism=mechanism, target='sample.call',
                    steps=['Read cases.txt', 'Verify both public examples'],
                    progress_signal='Both examples match', abandon_when='A counterexample',
                    evidence_ids=[], evaluation=dict(suitability=score, disposition='retain',
                        reason='Cheap public check', evidence_ids=[]))
    return dict(task_model=dict(problem='List truthiness', environment='Python', unknowns=[]),
                new_routes=[route('Empty input may fail', 'Boundary check', 0.9),
                            route('Ordinary input may fail', 'Check ordinary case first', 0.7)],
                existing_evaluations={}, reason='Verify the boundary first',
                evidence_ids=[], memory_use=[])


def checks():
    def case(arg, value):
        return dict(arguments=dict(command=f'python -c "import sample; print(sample.call({arg}))"',
                                   description='Test list case '+arg),
                    stdout_contains=[value], requirement_refs=['Q1'], gap_refs=[], gap_ids=[],
                    provenance=dict(author='critic', kind='independent_derivation',
                                    sources=[dict(kind='task', requirement_ref='Q1')],
                                    expected_rule='Public output for '+arg+' is '+value,
                                    independence='Derived only from the public task',
                                    derivation=f'{arg} has {int(arg != "[]")} members so it maps to {value}.'))
    edge=case('[]', 'empty')
    edge['contrast']=dict(risk='Always returns the ordinary value', variation='Zero members',
                          probe='call([])', oracle='Public empty result')
    return dict(decision='revise', requirements=[], gaps=[], new_gaps=[], gap_updates=[],
                checks=[case('[1]', 'present'), edge])


def read_item(req, name):
    schema=next(t for t in req['tools'] if t['name']=='read')['parameters']
    key=next(k for k in ('file_path','path','filePath') if k in schema['properties'])
    return dict(type='function_call', name='read', arguments=json.dumps({key:'/testbed/'+name}),
                id='fc_'+uuid.uuid4().hex, call_id='call_'+uuid.uuid4().hex, status='completed')


def stream(n, req):
    response=dict(id='resp_'+uuid.uuid4().hex, model=MODEL)
    yield dict(type='response.created', response=dict(response))
    if n in (1,2,3,4,6):
        if n==1:
            item=dict(type='function_call',name='bash',arguments=json.dumps({'command':"python -c 'print(1)'"}),
                      id='fc_'+uuid.uuid4().hex,call_id='call_'+uuid.uuid4().hex,status='completed')
        else:
            item=read_item(req, list(FILES)[n-2 if n<=4 else 3])
        yield dict(type='response.output_item.added', output_index=0,
                   item=dict(item, arguments='', status='in_progress'))
        yield dict(type='response.function_call_arguments.delta', output_index=0,
                   item_id=item['id'], delta=item['arguments'])
        yield dict(type='response.function_call_arguments.done', output_index=0,
                   item_id=item['id'], arguments=item['arguments'])
    else:
        text=json.dumps(req['input'])
        if n==5:
            msg=json.dumps(plan())
        elif 'actual_check_observations' in text:
            msg=json.dumps(dict(decision='accept', requirements=[], gaps=[], new_gaps=[],
                    gap_updates=[], checks=[], requirement_refs=['Q1'],
                    requirement_evidence=[dict(requirement_ref='Q1', evidence_ids=['E5','E6'],
                    reason='Empty and nonempty actual results rule out a constant answer.')]))
        elif 'plan_checks' in text:
            msg=json.dumps(checks())
        else:
            msg='I have finished.'
        part=dict(type='output_text', text=msg, annotations=[])
        item=dict(type='message', role='assistant', status='completed',
                  id='msg_'+uuid.uuid4().hex, content=[part])
        yield dict(type='response.output_item.added', output_index=0,
                   item=dict(item, content=[], status='in_progress'))
        yield dict(type='response.content_part.added', output_index=0, content_index=0,
                   part=dict(part, text=''))
        yield dict(type='response.output_text.delta', output_index=0, content_index=0, delta=msg)
    yield dict(type='response.output_item.done', output_index=0, item=item)
    yield dict(type='response.completed', response=dict(response, status='completed', output=[item],
               usage=dict(input_tokens=20, output_tokens=2, total_tokens=22)))


@contextlib.contextmanager
def offline_gate(job, policy, out, offline):
    n=job['prefix_requests']
    pending={}
    def record(event, lease, **data):
        with (out/'host-ledger.jsonl').open('a') as f:
            print(json.dumps(dict(fixture=True, peer='192.0.2.1', lease=lease, event=event, **data)), file=f)

    class Handler(mock.Fixture):
        def do_POST(self):
            nonlocal n
            req=json.loads(self.rfile.read(int(self.headers['content-length'])))
            if self.path=='/settle':
                lease=req['lease']
                if pending.pop(lease)!=req['usage']:
                    return self.send_error(409)
                record('settled', lease, usage=req['usage'])
                self.send_response(200)
                return self.end_headers()
            n+=1
            if self.path!='/model' or n>12 or req['model']!=MODEL:
                return self.send_error(409)
            lease=self.headers['X-Lease']
            frames=list(stream(n, req))
            response=frames[-1]['response']
            print('LOCAL_ONLY', job['arm'], n, response['output'][0]['type'], flush=True)
            pending[lease]=ledger_usage(response['usage'])
            record('reserved', lease, model=MODEL)
            record('headers', lease, status=200)
            record('terminal', lease, model=MODEL, response_id=response['id'], usage=pending[lease])
            self.send_response(200)
            self.send_header('Content-Type','text/event-stream')
            self.end_headers()
            for event in frames:
                self.wfile.write(('data: '+json.dumps(event)+'\n\n').encode())

    with patch.object(mock, 'Fixture', Handler):
        with mock.local(job, policy, out, offline, correct=True, repair=False) as d:
            yield d
    engine.check(not pending, 'Unsettled simulated request')


def main():
    os.umask(0o077)
    image=host.image_id(sys.argv[1] if len(sys.argv)>1 else 'swev35-frozen.local/pydata-xarray-7229:20261208')
    root=Path(tempfile.mkdtemp(prefix='offline-fork-', dir=engine.ROOT))
    print('OFFLINE_ONLY', root, flush=True)
    row=dict(id='swegym:fixture__fixture-1', benchmark='swegym', group='fixture', split='fixture')
    exp=engine.digest(['local-fixture', root.name])
    prefix=parent=None
    for arm,policy in [('parent',engine.NATIVE), ('child',dict(solo='deepen', rival='contrast'))]:
        job=engine.make(row,arm,exp,policy,prefix)
        work=root/arm/'work'
        work.mkdir(parents=True)
        for name,text in FILES.items():
            (work/name).write_text(text)
        (work/'EVO_TASK.md').write_text('The function sample.call must return empty for an empty list and present otherwise.')
        audit=root/arm/'audit'
        audit.mkdir()
        engine.save(audit/'fixture-only.json',dict(fixture=True, paid_requests=0, job=job))
        host.invoke(lambda spec:engine.invoke(job,spec,audit,parent=parent,test_gate=offline_gate),
                    job,image,['--network','none',*host.bind(work,'/testbed',False)],'/testbed')
        rows=engine.lines(next((audit/'kz').glob('*.jsonl')))
        choices=[r for r in rows if r['event']=='train_decision']
        engine.check(len(choices)==1 and choices[0]['state']=='rival' and
                     choices[0]['action']==policy['rival'],'incorrect branch decision')
        req=[r for r in engine.lines(audit/'provider-events.jsonl') if r['event']=='request']
        engine.check(req[0]['logical_request']==job['prefix_requests']+1, 'prefix sent twice')
        engine.check(any(r['event']=='critic_review' and r['accepted'] for r in rows),'missing review')
        if arm=='parent':
            prefix=engine.prefix_info(audit)
            engine.check(prefix['requests']==5 and prefix['tokens']==110 and prefix['spent']==450,'prefix charges')
            engine.check(len(engine.read(audit/'tape.json')['state']['denials'])==1,'missing denied tool')
            parent=audit
        else:
            proof=engine.read(audit/'prefix-proof.json')
            engine.check(proof['verified'] and proof['state_sha256']==prefix['state_sha'] and
                         proof['prefix_sha256']==prefix['sha'] and proof['first_paid_logical']==6,'invalid proof')
    print('OFFLINE_FORK_OK', root, flush=True)


if __name__=='__main__':
    main()
