import subprocess,json,pathlib,sys
R=pathlib.Path(__file__).parent
for case in ['visualwebarena-reddit-132-14703c-52','webarena_verified-539-0259b9-72','androidworld-SportsTrackerT-342592-19']:
 p=subprocess.run([sys.executable,str(R/'capture.py'),case],capture_output=True,text=True,timeout=1000)
 (R/(case+'-capture.log')).write_text(p.stdout+p.stderr)
 print(json.dumps({'case':case,'exit_code':p.returncode,'output':p.stdout[-1500:]}),flush=True)
