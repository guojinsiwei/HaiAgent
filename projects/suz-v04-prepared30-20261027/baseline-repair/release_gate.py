import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def verify():
    lock=json.loads((ROOT/'release-lock.json').read_text())
    for name,digest in lock['files'].items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
            raise RuntimeError('Frozen common-executor release changed: '+name)
    check=json.loads((ROOT/'validation.json').read_text())
    assert check['passed'] and check['model_calls']==0
    assert json.loads((ROOT/'fixed-memory/provenance.json').read_text())['ready_for_evaluation']
    return dict(passed=True,common_executor=True,per_task_environment_preflight_required=True)
