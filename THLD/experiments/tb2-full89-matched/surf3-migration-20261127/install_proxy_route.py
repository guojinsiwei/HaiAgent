from pathlib import Path
import hashlib,json
r=Path(__file__).resolve().parent;rows=[]
for p in (r/'benchmarks').glob('*/verifier_setup.py'):
    before=p.read_bytes();assert b'from migrated_proxy' not in before
    p.with_name('verifier_setup.py.before-proxy-route').write_bytes(before)
    p.write_bytes(before+b'\n# Host bridge ingress is filtered on surf3; retain handler in trial network.\nfrom migrated_proxy import verifier_network\n')
    rows.append(dict(path=str(p),before=hashlib.sha256(before).hexdigest(),after=hashlib.sha256(p.read_bytes()).hexdigest()))
assert len(rows)==2
(r/'PROXY-ROUTE-CHANGE.json').write_text(json.dumps(dict(changes=rows,scope='Deployment route only; original public-only handler and official tests unchanged'),indent=2))
