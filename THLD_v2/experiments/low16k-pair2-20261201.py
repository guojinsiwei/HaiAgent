"""Deploy and launch the requested lower-context paired experiment."""
from pathlib import Path
import base64, io, json, subprocess, zipfile

PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT/'experiments/v012-loop6-cap400-20261201'
BASE = PROJECT/'experiments/v010-loop6-cap400-20261201'
ROOT = '/mnt/data3/surf3/thld-v2-low16k-pair2-20261201'
files = {}
deploy = (SOURCE/'deploy.py').read_text()
deploy = deploy.replace("TASKS = ['portfolio-optimization', 'tune-mjcf', 'largest-eigenval', 'model-extraction-relu-logits', 'dna-assembly', 'regex-chess']", "TASKS = ['largest-eigenval', 'model-extraction-relu-logits']")
deploy = deploy.replace('total_tasks=6, fresh_tasks=6, concurrency=5', 'total_tasks=2, fresh_tasks=2, concurrency=2')
deploy = deploy.replace("'concurrency': 5", "'concurrency': 2").replace("'maxOutputTokens': 16384", "'maxOutputTokens': 4096").replace("'auxiliaryMaxOutputTokens': 16384", "'auxiliaryMaxOutputTokens': 4096")
deploy = deploy.replace("ready['deployment_sha256'] =", "ready.update(context_window=16384,max_output_tokens=4096,campaign_microcny=16000000,selection='Two historical-HLD success cases with reduced context and output; configuration differs from HLD.')\nready['deployment_sha256'] =")
files['deploy.py'] = deploy.encode()
files['entry.mjs'] = (SOURCE/'entry.mjs').read_text().replace('contextWindow: 128000','contextWindow: 16384').replace('16384','4096',0).replace('maxTokens: 16384','maxTokens: 4096').replace('auxiliaryMaxOutputTokens: 16384','auxiliaryMaxOutputTokens: 4096').replace('maxOutputTokens: 16384','maxOutputTokens: 4096').encode()
files['worker.py'] = (BASE/'worker.py').read_bytes()
files['agents.py'] = (BASE/'agents.py').read_bytes().replace(b'THLD_v2-0.1.0',b'THLD_v2-0.1.2')
coordinator = (BASE/'coordinator.py').read_text().replace('== 6','== 2').replace('== 5','== 2')
gate = """# Preserve the existing attempt and start the pair together after it exits.
previous = Path('/mnt/data3/surf3/thld-v2-v012-loop6-cap400-20261201')
while not (previous / 'finished.json').exists():
    if (ROOT / 'USER-STOP').exists(): sys.exit(0)
    save(ROOT / 'progress.json', {'time': time.time(), 'active': [], 'pending': [spec['task'] for spec in pending], 'waiting_for': str(previous), 'max_requests': 400, 'concurrency': 2})
    time.sleep(3)

"""
coordinator = coordinator.replace('while pending or running:', gate+'while pending or running:')
files['coordinator.py'] = coordinator.encode()
files['thld-v2-0.1.2.tgz'] = (PROJECT/'thld-v2-0.1.2.tgz').read_bytes()
payload=io.BytesIO()
with zipfile.ZipFile(payload,'w',zipfile.ZIP_DEFLATED) as archive:
    for name,data in files.items(): archive.writestr(name,data)
remote = """
from pathlib import Path
import io,subprocess,sys,zipfile
root=Path(ROOT)
root.mkdir()
with zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())) as archive: archive.extractall(root)
result=subprocess.run(['python3',str(root/'deploy.py')],cwd=root)
raise SystemExit(result.returncode)
"""
def command(code):
    return "python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(code.encode()).decode()+"'))\""
remote='ROOT='+repr(ROOT)+'\n'+remote
result=subprocess.run(['ssh','-T','-o','BatchMode=yes','surf3-new',command(remote)],input=payload.getvalue(),capture_output=True,timeout=300)
print(result.stdout.decode());print(result.stderr.decode()[-2500:]);result.check_returncode()
launch=(SOURCE/'launch.py').read_text()
# The launch script uses stdin for credentials and records exact PID/start identity.
launch=launch.replace('/mnt/data3/surf3/thld-v2-v012-loop6-cap400-20261201',ROOT).replace("['total_tasks']==6","['total_tasks']==2").replace("['concurrency']==5","['concurrency']==2").replace("'tasks':6,'concurrency':5","'tasks':2,'concurrency':2")
exec(compile(launch,'low16k-launch','exec'))
