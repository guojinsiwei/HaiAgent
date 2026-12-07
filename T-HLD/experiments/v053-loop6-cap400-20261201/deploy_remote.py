from pathlib import Path
import base64,io,json,subprocess,zipfile
R=Path(__file__).resolve().parent
files={n:(R/n).read_bytes() for n in ['deploy.py','coordinator.py']}
files['check_entry.py']=(R.parent/'v05-matched15-20261201/check_entry.py').read_bytes()
b=io.BytesIO()
with zipfile.ZipFile(b,'w',compression=zipfile.ZIP_DEFLATED) as z:
 for n,data in files.items():z.writestr(n,data)
code=r'''
from pathlib import Path
import io,subprocess,sys,zipfile
r=Path('/mnt/data3/surf3/t-hld-v053-loop6-cap400-20261201');r.mkdir()
with zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())) as z:
 assert set(z.namelist())=={'deploy.py','coordinator.py','check_entry.py'};z.extractall(r)
p=subprocess.run(['python3',str(r/'deploy.py')],cwd=r);assert p.returncode==0
p=subprocess.run([str(r/'venv/bin/python'),str(r/'check_entry.py')],cwd=r);assert p.returncode==0
'''
cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(code.encode()).decode()+'\'))"'
p=subprocess.run(['ssh','-T','-o','BatchMode=yes','surf3-new',cmd],input=b.getvalue(),capture_output=True,timeout=180)
print(p.stdout.decode(errors='replace'));print(p.stderr.decode(errors='replace')[-1500:]);raise SystemExit(p.returncode)
