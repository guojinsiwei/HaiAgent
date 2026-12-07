"""Restore the existing user's authorization record omitted by release copying."""
from pathlib import Path
import hashlib,json,time
P=Path('/data/share/lizh639');N=P/'kam-yz-engineering-rerun-20261029';C=P/'kam-yz-login-repair-20261030'
parent=json.loads((N/'experiment.json').read_text())
assert parent['authorized'] is True and parent['total_budget_cny']==800
target=C/'experiment.json'
if target.exists():
    assert json.loads(target.read_text())['authorized'] is True
else:
    parent.update(parent_root=str(N),authorization_metadata_restored_at=time.time())
    target.write_text(json.dumps(parent,indent=2))
receipt={'time':time.time(),'source':str(N/'experiment.json'),'target':str(target),'authorized_by_existing_user_instruction':True,
    'total_budget_cny':800,'file_sha256':hashlib.sha256(target.read_bytes()).hexdigest()}
(N/'history/restored-authorization-metadata.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
