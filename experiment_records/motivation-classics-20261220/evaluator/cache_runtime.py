from pathlib import Path
import subprocess,os
base=Path(__file__).resolve().parent
cache=base/'dependency-cache'
os.umask(0o077)
cache.mkdir(mode=0o700,exist_ok=True)
assert cache.resolve()==cache
subprocess.run(['docker','run','--rm','-i','--pull','never','--read-only',
                '--mount','type=bind,source=/mnt/data3/surf3/swev-delta-r43-20261215/parser,target=/opt/paired-parser,readonly',
                '--mount','type=bind,source='+str(base.parent/'data/tasks.json')+',target=/items.json,readonly',
                '--mount','type=bind,source='+str(cache)+',target=/cache',
                '--cap-drop','ALL','--user',str(os.getuid())+':'+str(os.getgid()),
                '--security-opt','no-new-privileges','--memory','768m','--cpus','0.5','--pids-limit','48',
                '-e','OPENBLAS_NUM_THREADS=1','-e','OMP_NUM_THREADS=1','python:3.12-slim','/opt/paired-parser/python/bin/python3','-IB','-'],
               input=(base/'stage_dependencies.py').read_bytes(),check=True,timeout=600)

