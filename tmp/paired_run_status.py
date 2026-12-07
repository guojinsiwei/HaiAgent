import json
from pathlib import Path
from collections import Counter

root = Path('/mnt/lizh639/bestfgs-runs/swe100-paired-v2')
for path in sorted((root / 'workers').glob('*.json')):
    data = json.loads(path.read_text())
    print('WORKER', json.dumps({k: v for k, v in data.items() if k != 'assigned_ids'}))
for method in ('bestfgs', 'raw'):
    states = [json.loads(p.read_text()) for p in (root / method / 'states').glob('*.json')]
    print('ARM', method, dict(Counter(s['status'] for s in states)))
    for state in states:
        if state['status'] == 'running':
            identity = state['id']
            logs = sorted((root / method / 'search' / identity / identity).glob('attempt-*/agent.log'))
            print('RUNNING', method, identity)
            for logfile in logs[-1:]:
                text = logfile.read_text(errors='replace')
                successes = text.count('模型响应已收到并解析为JSON') + text.count('模型响应已收到并解析为 JSON')
                errors = {word: text.count(word) for word in ('401', 'model_unavailable', 'Traceback', 'HTTP请求失败') if word in text}
                print('LOG', json.dumps({'path': str(logfile), 'bytes': logfile.stat().st_size,
                                         'parsed_model_responses': successes, 'error_markers': errors}))
                markers = [line for line in text.splitlines() if any(word in line for word in ('正在请求 deepseek', 'CLI执行结束', '模型响应已收到', 'Raw', 'raw'))]
                # No request headers, prompt bodies, response errors or environment.
                for line in markers[-3:]:
                    print('PROGRESS', line[:350])
for index in range(2):
    log = root / f'worker-{index}.console.log'
    if log.exists():
        lines = log.read_text(errors='replace').splitlines()
        print('CONSOLE', index, lines[-3:])
