"""Isolated zero-paid Linux tests. Never loads a live model configuration."""
import json,os,socket,sys,time,unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
os.chdir(ROOT);sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
# Test code uses mocked senders or localhost HTTP fixtures. Reject every Python
# socket connection to an external address even if a fixture regresses.
original=socket.socket.connect
def local_only(sock,address):
    if isinstance(address,tuple) and address[0] not in {'127.0.0.1','::1','localhost'}:
        raise AssertionError('External network forbidden in zero-paid preflight')
    return original(sock,address)
socket.socket.connect=local_only
for key in ['SUZ_API_KEY','OPENAI_API_KEY','ANTHROPIC_API_KEY']:
    os.environ.pop(key,None)
os.environ.update(CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
names=['test_stability','test_stream_transport','test_shared_budget','test_admission_linux']
started=time.time()
result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromNames(names))
receipt=dict(passed=result.wasSuccessful(),tests=result.testsRun,failures=len(result.failures),
    errors=len(result.errors),skipped=len(result.skipped),elapsed_seconds=time.time()-started,
    external_model_calls=0,scope='local pipes, Node RPC, loopback HTTP via real curl, Linux flock and SQLite')
(ROOT/'validation').mkdir(exist_ok=True)
(ROOT/'validation/linux-receipt.json').write_text(json.dumps(receipt,indent=2))
print(json.dumps(receipt));sys.exit(not result.wasSuccessful())
