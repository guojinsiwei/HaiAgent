import hashlib
import json
from pathlib import Path
import re
import sys
from datetime import datetime

sys.path.insert(0, '/mnt/lizh639/BestFGS-compare-v4/src')
from bestfgs.experiment_metrics import summarize_trace
root = Path('/mnt/lizh639/bestfgs-runs/swe100-paired-v2')
print('TIME', datetime.now().isoformat())
for method in ('bestfgs', 'raw'):
    for path in sorted((root / method / 'states').glob('*.json')):
        state = json.loads(path.read_text())
        identity = state['id']
        output = root / method / 'search' / identity
        child = json.loads((output / identity / 'status.json').read_text())
        attempt = Path(child['attempt'])
        trace = attempt / 'snapshots/cli-metrics.jsonl'
        metrics = summarize_trace(trace) if trace.exists() else {}
        result_path = attempt / 'agent-result.json'
        result = {}
        if state['status'] == 'completed':
            result = json.loads(result_path.read_text())
        summary = {'method': method, 'id': identity, 'status': state['status'],
                   'rounds': metrics.get('interaction_rounds'), 'tool_calls': metrics.get('tool_calls'),
                   'completed_tool_calls': metrics.get('completed_tool_calls'), 'trace_complete': metrics.get('trace_complete')}
        if result:
            pred = output / 'predictions.jsonl'
            rows = [json.loads(line) for line in pred.read_text().splitlines() if line.strip()]
            patch = attempt / 'model.patch'
            summary.update(stop_reason=result.get('stop_reason'), internal_succeeded=result.get('succeeded'),
                api_responses=result.get('model_usage', {}).get('api_responses'),
                last_failure_kind=result.get('model_usage', {}).get('last_failure_kind'),
                patch_bytes=patch.stat().st_size if patch.exists() else None,
                prediction_id_ok=len(rows) == 1 and rows[0]['instance_id'] == identity,
                prediction_hash_ok=hashlib.sha256(pred.read_bytes()).hexdigest() == state.get('predictions_sha256'),
                result_hash_ok=hashlib.sha256(result_path.read_bytes()).hexdigest() == child.get('result_sha256'),
                patch_matches_prediction=patch.read_text() == rows[0]['model_patch'] if patch.exists() and len(rows) == 1 else False)
        print('TASK', json.dumps(summary))
        if state['status'] == 'running':
            text = (attempt / 'agent.log').read_text(errors='replace')
            lines = text.splitlines()
            markers = [line for line in lines if any(word in line for word in ('迭代', '前沿', '优先', '本轮奖励', '选择', 'CLI执行结束', '节点数'))]
            print('RECENT_BEHAVIOR', json.dumps(markers[-8:], ensure_ascii=False))
            failures = [line for line in lines if 'HTTP请求失败' in line or 'Temporary failure in name resolution' in line or '本次模型请求未成功' in line]
            print('RECENT_FAILURES', json.dumps(failures[-3:], ensure_ascii=False))
