"""Use surf's installed Python runtime; keep experiment code and secrets on host."""
import os
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
native = Path('/mnt/data3/surf3/osworld-migration-20261112/home/osworld-v2-batch-20261111')
runtime = native/'software/py312'
packages = native/'receipts/deploy-Ahmh9dB3/venv/lib/python3.12/site-packages'
env = dict(os.environ, PYTHONHOME=str(runtime), LD_LIBRARY_PATH=str(runtime/'lib'),
           PYTHONPATH=os.pathsep.join(map(str,(root/'src',root,packages))),
           SSL_CERT_FILE='/etc/ssl/certs/ca-certificates.crt', PYTHONDONTWRITEBYTECODE='1',
           OPENBLAS_NUM_THREADS='1', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
exe = str(runtime/'bin/python3.12')
os.execve(exe,[exe,'-Bu',str(root/'surf_verified.py'),*sys.argv[1:]],env)
