from collections import Counter
from datetime import datetime, timedelta
import json
from pathlib import Path
import re

root = Path('/mnt/lizh639/bestfgs-runs/swe100-paired-v2')
cutoff = datetime(2026, 9, 18, 23, 45, 35)
out = {}
for method in ('raw', 'bestfgs'):
    counts = {'before_dns_change': Counter(), 'after_dns_change': Counter()}
    for path in (root / method / 'search').glob('*/*/attempt-*/agent.log'):
        for line in path.read_text(errors='replace').splitlines():
            match = re.match(r'(\d\d:\d\d:\d\d)', line)
            if not match:
                continue
            clock = match.group(1)
            stamp = datetime.fromisoformat(('2026-09-19' if clock < '12:00:00' else '2026-09-18') + 'T' + clock)
            c = counts['after_dns_change' if stamp >= cutoff else 'before_dns_change']
            if '正在请求 deepseek' in line: c['requests_started'] += 1
            if '模型响应已收到并解析为JSON' in line: c['parsed_responses'] += 1
            if 'Temporary failure in name resolution' in line: c['dns_errors'] += 1
            if '本次模型请求未成功' in line:
                if any(x in line for x in ('Extra data', 'Expecting', 'Invalid control', 'Unterminated')): c['json_errors'] += 1
                else: c['other_request_errors'] += 1
            if 'HTTP请求失败' in line: c['http_errors'] += 1
    states = [json.loads(p.read_text()) for p in (root / method / 'states').glob('*.json')]
    out[method] = {'counts': counts, 'ended': [
        {'id': s['id'], 'status': s['status'], 'reason': s.get('stop_reason'),
         'failure_kind': s.get('model_usage', {}).get('last_failure_kind'), 'attempt_count': s.get('attempt_count')}
        for s in states if s['status'] != 'running']}
print(json.dumps(out, ensure_ascii=False))
