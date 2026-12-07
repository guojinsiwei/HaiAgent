"""One-decision real-trajectory replay. No environment or GUI is constructed."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from .agent import MinimalGUIAgent, ProtocolFailure, ResourceLimit
from .experiment import EpisodeEvaluator, _close, _write


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def freeze(case, target):
    case = Path(case)
    trajectory = json.loads((case/'episode/trajectory.json').read_text())
    job = json.loads((case/'execution.json').read_text())
    if job['task']['split'] != 'train' or not trajectory['completed']:
        raise ValueError('fragment requires completed same-group training evidence')
    config = deepcopy(job['config']);config['allow_live'] = False
    class NoCalls:
        live = False
        def complete(self, *args):raise AssertionError('prefix reconstruction cannot call a model')
    agent = MinimalGUIAgent(config, NoCalls(), version=job['version'])
    transitions = trajectory['transitions']
    if not 0 <= target <= len(transitions):raise ValueError('missing decision index')
    for index in range(target):
        events = [e for e in trajectory['events'] if e['step'] == index]
        for event in events:
            if event.get('protocol_status') == 'accepted':
                agent._accept(event['role'], deepcopy(event['canonical_output']), deepcopy(event['input']))
        before = (case/'episode'/('frame-%03d.png' % index)).read_bytes()
        after = (case/'episode'/('frame-%03d.png' % (index+1))).read_bytes()
        tr = transitions[index]
        if (hashlib.sha256(before).hexdigest() != tr['before_sha256'] or
                hashlib.sha256(after).hexdigest() != tr['observation_sha256']):
            raise ValueError('trajectory screenshot hash mismatch')
        agent.observe_result(before, deepcopy(tr['action']), after, tr['feedback'])
    frame = (case/'episode'/('frame-%03d.png' % target)).read_bytes()
    if target < len(transitions) and hashlib.sha256(frame).hexdigest() != transitions[target]['before_sha256']:
        raise ValueError('current screenshot hash mismatch')
    fields = ('state', 'plan', 'semantic', 'feedback', 'transitions', 'last_error')
    snapshot = {k: deepcopy(getattr(agent, k)) for k in fields}
    snapshot['memory'] = agent.memory.records
    snapshot['requests'] = sum(e['step'] < target for e in trajectory['events'])
    record = dict(source_task_id=job['task']['task_id'], target=target,
                  trajectory_sha256=digest(trajectory), frame_sha256=hashlib.sha256(frame).hexdigest(),
                  context=snapshot, source_version_id=trajectory['version_id'])
    return record, frame, agent.previous_screenshot, job['task']['instruction']


class FragmentEvaluator(EpisodeEvaluator):
    fragment = True
    def __init__(self, config, tasks, directory, client_factory, env_factory, *,
                 stop_requested=lambda:False, episode_runner=None, **unused):
        self.config = deepcopy(config);self.client_factory = client_factory
        self.tasks = {task['task_id']: deepcopy(task) for task in tasks}
        self.live = client_factory.live
        self.directory = Path(directory);self.directory.mkdir(parents=True, exist_ok=False)
        self.armroot = self.directory.parent
        self.stop_requested = stop_requested;self.counter = 0;self.selected = {}

    def select(self, candidate, parent):
        # One available grounded decision suffices. No success/failure quota or
        # minimum number of independent tasks; coverage is disclosed, not faked.
        for record in candidate['new_experiences']:
            for source in record['sources']:
                for case in sorted((self.armroot/'train').glob('task-*')):
                    jobfile = case/'execution.json'
                    if not jobfile.exists():continue
                    job = json.loads(jobfile.read_text())
                    if job['task']['task_id'] != source['task_id']:continue
                    for step in source['steps']:
                        try:
                            frozen = freeze(case, max(0, step-1))
                        except (ValueError, KeyError, FileNotFoundError):continue
                        identity = 'fragment-' + digest(frozen[0])
                        spec = dict(task_id=identity, split='fragment')
                        self.selected[identity] = frozen
                        return [spec]
        return []

    def __call__(self, spec, version):
        if self.stop_requested():raise RuntimeError('user_stop')
        record, frame, previous, instruction = self.selected[spec['task_id']]
        self.counter += 1
        case = self.directory/('fragment-%05d' % self.counter);case.mkdir()
        _write(case/'input.json', record);(case/'frame.png').write_bytes(frame)
        if previous is not None:(case/'previous.png').write_bytes(previous)
        client = self.client_factory(case/'model', 'fragment')
        result = dict(task_id=spec['task_id'], version_id=version['version_id'],
            source_task_id=record['source_task_id'], input_sha256=digest(record),
            completed=True, engineering_error=False, score=0, cost=0,
            metric='production_protocol_and_executability', official_score=None,
            quality_gain_proven=False, actions=0, interaction_required=False)
        try:
            agent = MinimalGUIAgent(self.config, client, version=version, stop_requested=self.stop_requested)
            for key, value in record['context'].items():
                if key == 'memory':agent.memory._records = deepcopy(value)
                else:setattr(agent, key, deepcopy(value))
            agent.previous_screenshot = previous
            action = agent.next_action(instruction, frame)
            # The first requested interaction ends this replay. Never supply
            # historical next frames as consequences of a newly proposed action.
            result.update(score=1, protocol_valid=True, proposed_action=action,
                          interaction_required=action['type'] in ('gui', 'wait'))
            _write(case/'events.json', agent.events)
        except (ProtocolFailure, ResourceLimit, ValueError) as error:
            result.update(protocol_valid=False, error=str(error))
        except Exception as error:
            result.update(completed=False, engineering_error=True, error=str(error))
        finally:
            result['cost'] = getattr(client, 'cost', 0)
            result['actual_requests'] = getattr(client, 'actual_requests', 0)
            _write(case/'result.json', result);_close(client)
        return result
