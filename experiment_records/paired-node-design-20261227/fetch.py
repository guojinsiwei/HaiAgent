"""Offline candidate census. Re-run only with access to the original example-host logs."""
import subprocess,json,gzip,pathlib
p=pathlib.Path(__file__).resolve().parent
r=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-o','StrictHostKeyChecking=yes','research-host.invalid',
                  'cd /EXAMPLE_WORKSPACE/motivation-classics-20261220 && python3 -B -'],
                 input=(p/'candidates.py').read_bytes(),stdout=subprocess.PIPE,check=True)
result=json.loads(gzip.decompress(r.stdout))
assert len(result['data'])>=20
(p/'node_snapshot.json.gz').write_bytes(r.stdout)
print('sources',len(result['data']),result['excluded'])
