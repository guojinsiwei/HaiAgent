"""Idempotent cleanup of this worker's own browser and child processes."""
import json
import subprocess
import time

def start_fluxbox():
    # Keep the same initial WM settings, but move the writable rc out of the
    # image overlay. Under load the old rc write blocked in kernel super_lock.
    from pathlib import Path
    import shutil
    directory=Path('/tmp/suz-fluxbox')
    directory.mkdir(parents=True,exist_ok=True)
    source=Path.home()/'.fluxbox/init'
    target=directory/'init'
    if source.is_file():shutil.copyfile(source,target)
    return subprocess.Popen(['fluxbox','-rc',str(target)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

def close_desktop(env):
    errors=[]
    browser=getattr(env,'browser',None)
    env.browser=None
    if browser:
        try:contexts=list(browser.contexts)
        except Exception:contexts=[]
        for context in contexts:
            try:context.close()
            except Exception as exc:errors.append(type(exc).__name__)
        try:browser.close()
        except Exception as exc:errors.append(type(exc).__name__)
    playwright=getattr(env,'playwright',None)
    env.playwright=None
    if playwright:
        try:playwright.stop()
        except Exception as exc:errors.append(type(exc).__name__)
    processes=getattr(env,'processes',[])
    env.processes=[]
    for process in reversed(processes):
        try:
            if process.poll() is None:
                process.terminate()
                try:process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill();process.wait(timeout=60)
        except Exception as exc:
            from pathlib import Path
            phase=dict(error=type(exc).__name__,pid=process.pid)
            for name in ['stat','wchan']:
                try:phase[name]=Path('/proc',str(process.pid),name).read_text()[:500]
                except OSError:pass
            errors.append(phase)
    env.context=None
    if errors:
        with (env.directory/'desktop-cleanup-errors.jsonl').open('a') as handle:
            handle.write(json.dumps(dict(time=time.time(),errors=errors,task_result_unchanged=True))+'\n')
