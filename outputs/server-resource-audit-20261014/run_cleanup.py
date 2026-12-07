"""Transmit the approved, scoped cleanup over SSH; retain receipts locally."""
import base64
import datetime
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
manifest = json.loads((ROOT / 'A-owned-snapshot-candidates.json').read_text(encoding='utf-8'))
payload = dict(server=manifest['server'], authorization='User explicitly authorized deleting A if it is historical LongHorizonTerminalBench snapshots, on 2026-10-14.',
               images=[{k:r[k] for k in ('id', 'tags', 'owner', 'ownership_record')} for r in manifest['images']])
source = (ROOT / 'delete_approved_snapshots.py').read_text(encoding='utf-8')
source = source.replace('__PAYLOAD_BASE64__', base64.b64encode(json.dumps(payload).encode()).decode())
stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
receipt = ROOT / f'cleanup-{stamp}.jsonl'
print(json.dumps(dict(kind='local_start', receipt=str(receipt), approved=len(payload['images']))), flush=True)
p = subprocess.Popen(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=12', '-o', 'ServerAliveInterval=20',
                      '-o', 'ServerAliveCountMax=6', '-i', 'C:/Users/54177/.ssh/cubestudio_notebook',
                      'lizh639@172.16.108.236', 'python3', '-'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
p.stdin.write(source.encode())
p.stdin.close()
with receipt.open('w', encoding='utf-8') as log:
    for raw in p.stdout:
        line = raw.decode('utf-8', errors='replace')
        log.write(line)
        log.flush()
        try:
            event = json.loads(line)
            display = {k:v for k,v in event.items() if k not in ('results', 'unresolved', 'remaining_approved')}
            if 'remaining_approved' in event:
                display['remaining_approved'] = len(event['remaining_approved']) if isinstance(event['remaining_approved'], list) else event['remaining_approved']
            print(json.dumps(display, ensure_ascii=False), flush=True)
            if event['kind'] == 'final':
                (ROOT / 'cleanup-final.json').write_text(json.dumps(event, ensure_ascii=False, indent=2), encoding='utf-8')
        except ValueError:
            print(line[:500], flush=True)
stderr = p.stderr.read().decode(errors='replace')
code = p.wait()
if stderr:
    print(stderr[-5000:], file=sys.stderr, flush=True)
print(json.dumps(dict(kind='local_exit', exit_code=code, receipt=str(receipt))), flush=True)
sys.exit(code)
