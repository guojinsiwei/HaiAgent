import pathlib,subprocess,sys,json
R=pathlib.Path(__file__).parent
for case in ['visualwebarena-reddit-132-14703c-52','webarena_verified-668-03e75c-70']:
 p=subprocess.run([sys.executable,str(R/'scan.py'),case],capture_output=True,text=True,timeout=1200)
 (R/(case+'-scan.log')).write_text(p.stdout+p.stderr);print(json.dumps({'case':case,'exit_code':p.returncode,'output':p.stdout[-2500:],'error':p.stderr[-500:]}),flush=True)
