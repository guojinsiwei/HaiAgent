from pathlib import Path
import hashlib,json,shutil,time,compileall
P=Path('/data/share/lizh639');D=P/'gui-priority-repair-20261030'
read=lambda p:json.loads(p.read_text())
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,indent=2))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
roots=[]
for kind,old,new in [
 ('YZ',P/'kam-yz-login-repair-20261030',P/'yz-priority-repair-20261030'),
 ('baselines',P/'gui-methods-r20-20261028/opencua-r1',P/'methods-priority-repair-20261030/opencua-r1'),
 ('bare',P/'opencua-matched100-20261030',P/'bare-priority-repair-20261030')]:
    assert not new.exists(),str(new)
    def ignore(path,names):
        skip={'runs','preflights','preflight','archives','logs','__pycache__','.test-tmp','historical-attempts','history','snapshots','validation','delivery'}
        if Path(path)==old:skip.update({'accounting','control','secrets','dispatch-process.json','queue-state.json','status.json','dispatch.lock','STOP','task-holds.json'})
        return [n for n in names if n in skip or n.endswith('.log') or n.endswith('.tar.gz')]
    shutil.copytree(old,new,symlinks=True,ignore=ignore)
    campaign=new.parent if kind=='baselines' else new
    oldcampaign=old.parent if kind=='baselines' else old
    for name in ['accounting','secrets']:
        (campaign/name).symlink_to((oldcampaign/name).resolve(),target_is_directory=True)
    if kind=='baselines':(campaign/'.venv').symlink_to((oldcampaign/'.venv').resolve(),target_is_directory=True)
    else:
        (new/'control').mkdir()
        for name in ['admission','environment-start']:(new/'control'/name).symlink_to((P/'kam-yz-engineering-rerun-20261029/control'/name).resolve(),target_is_directory=True)
        overrides=old/'control/task-budget-overrides.json'
        save(new/'control/task-budget-overrides.json',read(overrides) if overrides.exists() else {})
    for name in ['logs','gates','history','validation']:(new/name).mkdir(exist_ok=True)
    for f in new.rglob('*'):
        if f.is_symlink() or not f.is_file() or f.suffix not in ['.py','.json','.mjs']:continue
        if any(x.is_symlink() for x in f.parents if x!=new):continue
        text=f.read_text().replace(str(old),str(new))
        if kind=='baselines':text=text.replace(str(oldcampaign),str(campaign))
        f.write_text(text)
    for link in (new/'environments').glob('**/SUZ'):
        if link.is_symlink():link.unlink();link.symlink_to(new/('opencua_base' if kind=='baselines' else 'SUZ'),target_is_directory=True)
    shutil.copyfile(P/'opencua-matched100-20261030/webarena-verified-full.json',campaign/'webarena-verified-full.json')
    webroots=list((new/'environments/webarena_verified').iterdir()) if kind=='baselines' else [new/'environments/webarena_verified']
    for root in webroots:
        if not (root/'launch.py').exists():continue
        harness=root/'harness'
        for name in ['browser_evidence.py','shopping_login.py']:shutil.copyfile(D/name,harness/name)
        f=harness/'web_worker.py';text=f.read_text()
        start=text.index("                page.goto(url+'/customer/account/login/'")
        end=text.index("            elif site=='gitlab':",start)
        text=text[:start]+"                from shopping_login import login_shopping\n                login_shopping(page,setup,url,self.directory)\n"+text[end:]
        marker='        self.context.set_default_timeout(60000)'
        assert marker in text
        text=text.replace(marker,marker+'\n        from browser_evidence import RequestDrain\n        self.request_drain=RequestDrain(self.context)')
        marker="        env.close();env=None;status['stage']='ready_for_official_grading'"
        assert marker in text
        text=text.replace(marker,"        from browser_evidence import finalize_browser\n        finalize_browser(env)\n"+marker)
        f.write_text(text)
        f=root/'launch.py';text=f.read_text()
        text=text.replace("configs['__'+site.upper()+'__']={'urls':[url],'active_url_idx':0}","configs['__'+site.upper()+'__']={'urls':[url+'/admin' if site=='shopping_admin' else url],'active_url_idx':0}")
        text=text.replace("inputs['start_urls']=[u.replace('__'+key.upper()+'__',value) for u in inputs['start_urls']]","inputs['start_urls']=[u.replace('__'+key.upper()+'__',value+'/admin' if key=='shopping_admin' else value) for u in inputs['start_urls']]")
        marker="            if site=='reddit':\n"
        assert marker in text
        tuning="""            if site=='reddit':
                # Change only this newly created task container, before inference.
                command=['python3','-c',"from pathlib import Path; p=Path('/etc/nginx/conf.d/default.conf'); s=p.read_text(); s=s.replace('fastcgi_pass 127.0.0.1:9000;', 'fastcgi_read_timeout 600s; fastcgi_pass 127.0.0.1:9000;'); p.write_text(s)"]
                tuned=container.exec_run(command)
                if tuned.exit_code!=0:raise RuntimeError('Reddit nginx timeout configuration failed')
                tested=container.exec_run(['nginx','-t'])
                if tested.exit_code!=0:raise RuntimeError('Reddit nginx configuration invalid')
                reloaded=container.exec_run(['nginx','-s','reload'])
                if reloaded.exit_code!=0:raise RuntimeError('Reddit nginx reload failed')
"""
        text=text.replace(marker,tuning)
        f.write_text(text)
    # Exact unchanged algorithm source; physical harness has separate validation.
    algorithm=new/('adapters' if kind=='baselines' else 'SUZ')
    oldalgorithm=old/('adapters' if kind=='baselines' else 'SUZ')
    checks={}
    for f in algorithm.rglob('*'):
        if f.is_file() and f.suffix in ['.py','.mjs','.json'] and '__pycache__' not in f.parts:
            rel=f.relative_to(algorithm)
            if sha(f)!=sha(oldalgorithm/rel):shutil.copyfile(oldalgorithm/rel,f)
            assert sha(f)==sha(oldalgorithm/rel),str(rel);checks[str(rel)]=sha(f)
    assert read(new/'jobs.json')==read(old/'jobs.json')
    for cfgpath in (new/'environments').glob('**/model-config.json'):
        cfg=read(cfgpath);cfg.update(max_steps=2**53-1,max_requests=2**53-1,max_seconds=2**53-1)
        cfg.update(transport_gate_directory=str(P/'kam-yz-engineering-rerun-20261029/control/admission/model'),controller_gate_directory=str(P/'kam-yz-engineering-rerun-20261029/control/admission/controller'))
        save(cfgpath,cfg)
    lock=read(new/'release-lock.json');names=set(lock['files'])
    for root in webroots:
        if (root/'harness/browser_evidence.py').exists():
            names.update(str((root/'harness'/name).relative_to(new)) for name in ['browser_evidence.py','shopping_login.py'])
    lock.update(files={n:sha(new/n) for n in sorted(names)},revision='priority-browser-evidence-20261030',time=time.time());save(new/'release-lock.json',lock)
    save(new/'repair-provenance.json',dict(source=str(old),algorithms_unchanged=checks,original_budget_db=str((campaign/'accounting/budget.sqlite').resolve()),requires_new_preflight=True))
    assert compileall.compile_dir(str(new),quiet=1,maxlevels=5)
    roots.append(dict(kind=kind,root=str(new),campaign=str(campaign)))
save(D/'build.json',dict(time=time.time(),releases=roots,model_calls=0,ready_for_paid_runs=False))
print(json.dumps(roots))
