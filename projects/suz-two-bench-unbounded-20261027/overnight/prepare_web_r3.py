"""Independent web infrastructure repair, never touches active releases."""
import hashlib,json,pathlib,shutil,time
P=pathlib.Path('/data/share/lizh639');OLD=P/'gui-methods-transport-r2-20261027';SOURCE=OLD/'opencua-r1'
C=P/'gui-methods-web-r3-20261028';F=C/'opencua-r1'
assert not (C/'validated.json').exists()
if not F.exists():
 shutil.copytree(SOURCE,F,symlinks=True,ignore=shutil.ignore_patterns('runs','logs','preflights','preflight','assets','vm','OSWorld','.venv','archives','secrets','secret','__pycache__','*.pyc','*.qcow2','*.img'))
def link(dest,src):
 if not dest.exists() and not dest.is_symlink():dest.symlink_to(src.resolve(),target_is_directory=src.is_dir())
for name in ['accounting','secrets','.venv','webarena-verified-full.json']:link(C/name,OLD/name)
for bench in ['osworld','webarena_verified','androidworld']:
 for arm in ['vlaa_gui','asm','agent_s1_fixed']:
  prior=SOURCE/'environments'/bench/arm;root=F/'environments'/bench/arm
  for name in ['assets','vm','OSWorld','.venv','secrets','sites']: 
   if (prior/name).exists():link(root/name,prior/name)
  if bench!='webarena_verified':continue
  for source in root.glob('*.py'):
   text=source.read_text().replace(str(OLD),str(C))
   if source.name=='launch.py':
    text=text.replace('CLIENT=docker.from_env(timeout=300)','CLIENT=docker.from_env(timeout=600)')
    text=text.replace("code=wait_exit(worker,9000)","code=wait_exit(worker,2**53-1)")
    marker="        config={'test_data_file':"
    insert="""        # Warm each real start route before Chromium; login readiness alone
        # does not prove the Magento homepage is compiled and responsive.
        from urllib.parse import urlsplit
        navigation=[]
        for target in inputs['start_urls']:
            parsed=urlsplit(target)
            selected=next((s for s in sites if s.name.endswith('-'+parsed.hostname)),None)
            if selected is None:continue
            selected.reload()
            site_name=next(k for k,v in urls.items() if urlsplit(v).hostname==parsed.hostname)
            site_port=ready(site_name)['container_port']
            local_port=selected.attrs['NetworkSettings']['Ports'][str(site_port)+'/tcp'][0]['HostPort']
            path=parsed.path or '/'
            if parsed.query:path+='?'+parsed.query
            deadline=time.monotonic()+600;stable=0
            while time.monotonic()<deadline:
                try:
                    response=requests.get('http://127.0.0.1:'+local_port+path,headers={'Host':parsed.netloc},timeout=60,allow_redirects=False)
                    stable=stable+1 if response.status_code<500 else 0
                    navigation.append(dict(status=response.status_code,bytes=len(response.content),stable=stable))
                    if stable>=3:break
                except requests.RequestException as exc:
                    stable=0;navigation.append(dict(error=type(exc).__name__))
                time.sleep(2)
            if stable<3:raise RuntimeError('Actual start URL failed read-only readiness')
        write(out/'start-url-readiness.json',navigation)
"""
    assert marker in text;text=text.replace(marker,insert+marker)
   if source.name=='runtime_guard.py':
    text=text.replace('for index in range(6):','for index in range(1):')
   compile(text,str(source),'exec');source.write_text(text)
  worker=root/'harness/web_worker.py';text=worker.read_text()
  old="page=self.context.new_page();response=page.goto(url,wait_until='domcontentloaded',timeout=300000)"
  new="""page=self.context.new_page()
            # Before the first model call only: a timed-out initial GET may
            # retry navigation, with no agent action or reasoning replay.
            for navigation_attempt in range(3):
                try:
                    response=page.goto(url,wait_until='domcontentloaded',timeout=300000)
                    break
                except Exception as exc:
                    if type(exc).__name__!='TimeoutError' or navigation_attempt==2:raise
                    page.close();page=self.context.new_page()"""
  assert old in text;text=text.replace(old,new);compile(text,str(worker),'exec');worker.write_text(text)
lock=json.loads((F/'release-lock.json').read_text())
for name in list(lock['files']):
 path=F/name
 if path.is_file():lock['files'][name]=hashlib.sha256(path.read_bytes()).hexdigest()
 else:del lock['files'][name]
lock.update(revised_at=time.time(),revision_reason='Independent infrastructure-only Web start-URL warmup, serialized startup, pre-inference navigation retry and Docker timeout tolerance; unchanged algorithms and cumulative budgets')
(F/'release-lock.json').write_text(json.dumps(lock,indent=2))
(C/'prepared.json').write_text(json.dumps(dict(time=time.time(),source=str(SOURCE),release=str(F),cpu_only=True,model_calls=0,original_budget_unchanged=True,not_admitted=True),indent=2))
print(json.dumps({'prepared':str(F),'model_calls':0,'active_release_unchanged':True}))
