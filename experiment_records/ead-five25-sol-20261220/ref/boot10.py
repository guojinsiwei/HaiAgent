from pathlib import Path
import sys
sys.path.insert(1,str(Path(__file__).resolve().parent/'finish'))
import engine,stream81,budget81
from engine import ROOT,gate,check
from relay10 import _route

def setup():
    engine.setup()
    stream81.install()
    # Clean full tasks never consult a historical prefix.
    def setup_worker(job,tmp):
        import adapter
        overrides=adapter.prepare_files(job,tmp)
        stream81.adapt(tmp)
        return overrides
    engine.prepare_files=setup_worker
    budget81.install()

def route():
    check(not any((ROOT/p).exists() for p in ('HOLD','STOP','USER-STOP')),'operator hold')
    return _route(gate)
