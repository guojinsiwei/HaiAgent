"""Frozen real-frame protocol regression; never constructs a GUI environment."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sys


def prepare(root, stage):
    fixtures = []
    seen = set()
    for case in sorted((root/'arms').glob('*/train/task-*')):
        trace_path = case/'episode/trajectory.json'
        result_path = case/'episode/result.json'
        if not trace_path.exists() or not result_path.exists():
            continue
        result = json.loads(result_path.read_text())
        if result['status'] != 'model_protocol_failure':
            continue
        trace = json.loads(trace_path.read_text())
        rejected = [e for e in trace['events'] if e.get('role')=='solver' and e.get('protocol_status')=='rejected']
        if not rejected:
            continue
        event = rejected[-1]
        error = event.get('protocol_error', '')
        if error in seen:
            continue
        seen.add(error)
        fixtures.append((case, trace, event, 'failure'))
        if len(fixtures) == 4:
            break
    for arm in ['baseline', 'exploration_local']:
        for case in sorted((root/'arms'/arm/'train').glob('task-*')):
            if not (case/'episode/trajectory.json').exists():
                continue
            trace = json.loads((case/'episode/trajectory.json').read_text())
            events = [e for e in trace['events'] if e.get('role')=='solver' and e.get('protocol_status')=='accepted']
            if events:
                fixtures.append((case, trace, events[0], 'normal'))
                break
    output = []
    for i, (case, trace, event, kind) in enumerate(fixtures):
        directory = stage/'regression-inputs'/('case-%02d'%i)
        directory.mkdir(parents=True)
        source = case/'episode'/('frame-%03d.png'%event['step'])
        shutil.copyfile(source, directory/'frame.png')
        execution = json.loads((case/'execution.json').read_text())
        fixture = {'kind':kind, 'original_case':str(case), 'config':execution['config'],
                   'version':execution['version'], 'instruction':execution['task']['instruction'],
                   'payload':event['input'], 'failed_output':event.get('output'),
                   'original_error':event.get('protocol_error'),
                   'transitions':trace['transitions'][:event['step']]}
        (directory/'fixture.json').write_text(json.dumps(fixture, indent=2))
        output.append({'directory':str(directory), 'kind':kind,
                       'input_sha256':hashlib.sha256((directory/'fixture.json').read_bytes()).hexdigest(),
                       'frame_sha256':hashlib.sha256(source.read_bytes()).hexdigest()})
    (stage/'regression-inputs.json').write_text(json.dumps(output, indent=2))
    return output


def run(root, stage, variant):
    runtime = root/'runtime' if variant=='old' else stage/'runtime'
    sys.path[:0] = [str(runtime), str(runtime/'yz_source')]
    from additive.agent import MinimalGUIAgent
    from additive.client import MeteredModelClient
    output = []
    for row in json.loads((stage/'regression-inputs.json').read_text()):
        directory = Path(row['directory'])
        fixture = json.loads((directory/'fixture.json').read_text())
        target = stage/'regression-results'/variant/directory.name
        target.mkdir(parents=True)
        client = MeteredModelClient(fixture['config'], json.loads((root/'transport.json').read_text()), target/'model')
        class Injected:
            live=True
            model=client.model
            reasoning_effort=client.reasoning_effort
            count=0
            def complete(self, role, messages):
                self.count += 1
                if fixture['kind']=='failure' and self.count==1:
                    return copy.deepcopy(fixture['failed_output'])
                return client.complete(role, messages)
        agent = MinimalGUIAgent(fixture['config'], Injected(), version=fixture['version'])
        agent.transitions = copy.deepcopy(fixture['transitions'])
        agent.plan = copy.deepcopy(fixture['payload'].get('current_plan'))
        agent.memory._records = copy.deepcopy(fixture['payload'].get('task_local_experiences', []))
        def context(instruction, role):
            payload = copy.deepcopy(fixture['payload'])
            if variant=='new' and fixture['config']['features']['local_memory']:
                payload['accepted_source_steps'] = [t['step'] for t in payload.get('transitions', [])]
            return payload
        agent._context = context
        result = {**row, 'variant':variant, 'gui_actions':0}
        try:
            action = agent.next_action(fixture['instruction'], (directory/'frame.png').read_bytes())
            result.update(gate='accepted', action=action,
                          stopped_at='first proposed GUI/terminal action; no execution or new observation')
        except Exception as error:
            result.update(gate='rejected', error=type(error).__name__+': '+str(error)[:800])
        finally:
            result.update(actual_model_calls=client.actual_requests, cost=client.cost)
            client.close()
        (target/'result.json').write_text(json.dumps(result, indent=2))
        output.append(result)
        print(json.dumps(result), flush=True)
    (stage/('regression-'+variant+'.json')).write_text(json.dumps(output, indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('mode', choices=['prepare','old','new'])
    p.add_argument('root', type=Path)
    args=p.parse_args()
    stage=args.root/'maintenance/protocol-v3'
    if args.mode=='prepare':
        print(json.dumps(prepare(args.root, stage)), flush=True)
    else:
        run(args.root, stage, args.mode)
