"""Bind experiment splits to task contents and underlying benchmark instances."""

import hashlib
import json


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def task_record(task):
    environment = task.get('environment_task')
    if environment is None:
        environment = {key: value for key, value in task.items() if key not in ('task_id', 'split')}
    if not isinstance(environment, dict):
        raise ValueError('environment_task must be an object')
    # An outer ID or split alias does not change the benchmark instance.
    environment = {key: value for key, value in environment.items() if key not in ('id', 'task_id', 'split')}
    return {'task_id': task['task_id'], 'split': task['split'],
            'instance_sha256': digest(environment), 'task_sha256': digest(task)}


def freeze_tasks(tasks):
    records = [task_record(task) for task in tasks]
    for key in ('task_id', 'instance_sha256'):
        if len({row[key] for row in records}) != len(records):
            raise ValueError('duplicate task ID or benchmark instance in manifest')
    return records


def check_task(config, task):
    manifest = config.get('task_manifest', [])
    if not manifest:
        if config.get('allow_live'):
            raise ValueError('live episodes require a frozen task manifest')
        return
    if task_record(task) not in manifest:
        raise ValueError('task contents or split differ from the frozen manifest')
