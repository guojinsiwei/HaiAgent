"""Bound the Harbor solver even if the in-container runner has disappeared."""
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def docker(*args):
    return subprocess.check_output(['docker', *args], timeout=20, text=True).strip()


def main_container(project):
    ids = docker('ps', '--no-trunc', '-q', '--filter', f'label=com.docker.compose.project={project}',
                 '--filter', 'label=com.docker.compose.service=main').splitlines()
    if len(ids) != 1:
        raise RuntimeError('Expected one running Harbor main container')
    return ids[0]


def stop_owned(project, container):
    if main_container(project) != container:
        raise RuntimeError('Harbor container identity changed')
    docker('stop', '--time', '10', container)


def run_watchdog(project, container, receipt, wait_seconds):
    # Separate host process. The native 7,200-second deadline remains authoritative;
    # this prevents an infrastructure hang if the solver's timer disappears.
    time.sleep(wait_seconds)
    details = dict(container=container, project=project, time=time.time(), state='host_timeout')
    receipt.write_text(json.dumps(details) + '\n')
    try:
        stop_owned(project, container)
    except (RuntimeError, subprocess.SubprocessError) as error:
        details.update(state='host_cleanup_error', error_type=type(error).__name__)
    else:
        details['state'] = 'host_stopped_owned_container'
    receipt.write_text(json.dumps(details) + '\n')


@contextlib.contextmanager
def solver_watchdog(env, receipt):
    from harbor.environments.docker.docker import _sanitize_docker_compose_project_name

    project = _sanitize_docker_compose_project_name(env.session_id)
    container = main_container(project)
    argv = [sys.executable, str(Path(__file__).resolve()), project, container, str(receipt), '7215']
    environment = {name: value for name, value in os.environ.items() if 'API_KEY' not in name and not name.startswith('CAMPAIGN_BUDGET_')}
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, start_new_session=True, env=environment) as worker:
        try:
            yield
        finally:
            # Let a watchdog that already owns cleanup finish its bounded operation.
            if worker.poll() is None and not receipt.exists():
                worker.terminate()
            try:
                worker.wait(timeout=25)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait(timeout=5)


if __name__ == '__main__':
    project, container, receipt, seconds = sys.argv[1:]
    run_watchdog(project, container, Path(receipt), float(seconds))
