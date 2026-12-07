"""Native OSWorld worker and task-case adapter for the paired online stream."""
import hashlib
import json
from pathlib import Path


def task_spec(job):
    raw=Path(job['task_file']).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=job['task_sha256']:
        raise ValueError('pinned OSWorld task changed')
    task=json.loads(raw)
    if task['id']!=job['id']:
        raise ValueError('OSWorld task identity changed')
    return task


def environment(job, cache):
    return {'provider_name':'docker','path_to_vm':job['path_to_vm'],
            'cache_dir':str(cache),'headless':True,'screen_size':[1920,1080],
            'recording_update':'off'}


def run_episode(cfg, job, out, node):
    from desktop_env.desktop_env import DesktopEnv
    from python.collaboration_learning import _bytes
    from python.evaluation_runner import await_desktop_frame, readiness_policy, write_json
    from python.run_osworld import run_task
    from python.suz_agent import SUZAgent

    class ReadyDesktop:
        def __init__(self, desktop):
            self.desktop=desktop

        def __getattr__(self, name):
            return getattr(self.desktop,name)

        def reset(self, **kwargs):
            observation=self.desktop.reset(**kwargs)
            return {**observation,'screenshot':await_desktop_frame(self.desktop,readiness_policy({}),out)}

    task=task_spec(job)
    write_json(out/'task.json',task)
    desktop=agent=None
    try:
        desktop=DesktopEnv(**environment(job,out/'cache'),action_space='pyautogui',
                           require_a11y_tree=False,require_terminal=False)
        agent=SUZAgent(cfg,out,node=node)
        result=run_task(agent,ReadyDesktop(desktop),task,out)
        if (result.get('error') or result.get('grading_error') or result.get('official_score') is None
            or result.get('outcome_kind')=='engineering_failure'):
            raise RuntimeError('OSWorld episode did not produce a valid score')
        snapshot=json.loads((out/'controller.json').read_bytes())
        (out/'batch-source.json').write_bytes(_bytes(snapshot))
    finally:
        if agent is not None:
            agent.close()
        if desktop is not None:
            desktop.close()
