import json
from pathlib import Path
root = Path('/mnt/lizh639/bestfgs-runs/swe100-paired-v2/raw')
for p in sorted((root / 'states').glob('*.json')):
    state = json.loads(p.read_text())
    if state.get('model_usage', {}).get('last_failure_kind') != 'model_output':
        continue
    attempt = Path(state['attempt'])
    print('TASK', state['id'])
    print('FILES', [x.name for x in attempt.iterdir() if x.is_file()])
    lines = (attempt / 'agent.log').read_text(errors='replace').splitlines()
    relevant = [line for line in lines if '本次模型请求未成功' in line or 'HTTP请求失败' in line or '执行命令' in line]
    print('ERRORS_AND_COMMANDS', json.dumps(relevant[-9:], ensure_ascii=False))
    trace = attempt / 'snapshots/cli-metrics.jsonl'
    print('TOOLS', state.get('tool_calls'), 'ROUNDS', state.get('interaction_rounds'))
