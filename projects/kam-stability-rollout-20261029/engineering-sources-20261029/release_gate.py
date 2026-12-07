import hashlib,json
from pathlib import Path
R=Path(__file__).resolve().parent
def verify():
 for name,digest in json.loads((R/'release-lock.json').read_text())['files'].items():
  assert hashlib.sha256((R/name).read_bytes()).hexdigest()==digest,name
 return dict(passed=True,release_sha256=hashlib.sha256((R/'release-lock.json').read_bytes()).hexdigest(),model_calls=0)
