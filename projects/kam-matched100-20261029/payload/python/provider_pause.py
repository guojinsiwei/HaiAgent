"""Shared provider pause and per-request credential reload. No model inference."""
import json
import os
import time
from pathlib import Path

def wait_while_held(config):
    name = config.get('provider_hold_file')
    while name and Path(name).exists():
        time.sleep(.5)

def current_key(config):
    name = config.get('provider_key_file')
    return Path(name).read_text().strip() if name else os.environ.get(config.get('api_key_env', 'SUZ_API_KEY'), '')

def hold_and_wait(config, status):
    path = Path(config['provider_hold_file'])
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.' + str(os.getpid()) + '.tmp')
    temp.write_text(json.dumps(dict(http_status=status, time=time.time(), reason='provider credit/authentication rejected', resume='replace API credential, then explicitly clear this hold')))
    temp.replace(path)
    wait_while_held(config)
