"""Reject known verifier dependency failures before any model task is admitted."""
import json
from pathlib import Path

def check_dependencies(task, trial):
    report=json.loads((Path(trial)/'verifier/ctrf.json').read_text())
    for row in report['results']['tests']:
        trace=str(row.get('trace',''))
        if task=='qemu-alpine-ssh' and 'FileNotFoundError' in trace and "'sshpass'" in trace:
            raise RuntimeError('waiting_dependency:sshpass; zero-model preflight failed, no paid attempt admitted')

if __name__=='__main__':
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'verifier';p.mkdir()
        f=p/'ctrf.json'
        f.write_text(json.dumps({'results':{'tests':[{'trace':"FileNotFoundError: No such file or directory: 'sshpass'"}]}}))
        try:check_dependencies('qemu-alpine-ssh',d)
        except RuntimeError as e:assert 'waiting_dependency' in str(e)
        else:raise AssertionError('Missing executable admitted')
        f.write_text(json.dumps({'results':{'tests':[{'trace':"FileNotFoundError: /app/output.txt"}]}}))
        check_dependencies('code-from-image',d)
    print('2 dependency admission checks passed; zero model calls')
