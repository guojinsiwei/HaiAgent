"""Patch future imports only; existing private browser sessions are untouched."""
from pathlib import Path
import json
import time

ROOT=Path('/mnt/lizh639/jz-webarena-lite-20261107/solver-seed')

def main():
    p=ROOT/'lite_worker.py';s=p.read_text()
    if 'asynchronous engineering lease' not in s:
        p.with_suffix('.before-engineering-v3.py').write_text(s)
        s=s.replace("    lease=rpc(broker,'/lease',{'sites':raw['sites']})", '''    # asynchronous engineering lease: one creation job, read-only polling
    if ':21984' in broker['service']:
        from lease_queue import acquire,case_of
        lease=acquire(broker,raw['sites'],rpc,case=case_of(client),stopped=lambda:(root/'USER-STOP.json').exists())
    else:lease=rpc(broker,'/lease',{'sites':raw['sites']})''')
        needle="        from additive.webarena_lite import WebArenaLiteEnvironment\n"
        assert needle in s
        s=s.replace(needle,"        from browser_compat import install\n        install()\n"+needle)
        compile(s,str(p),'exec');p.write_text(s)
    p=ROOT/'rpc_client.py';s=p.read_text()
    if 'self.evidence_directory=directory' not in s:
        p.with_suffix('.before-engineering-v3.py').write_text(s)
        s=s.replace('directory=Path(scope);directory.mkdir(parents=True,exist_ok=True)',
                    'directory=Path(scope);directory.mkdir(parents=True,exist_ok=True);self.evidence_directory=directory')
        compile(s,str(p),'exec');p.write_text(s)
    p=ROOT.parent/'runtime-official/browser_env/auto_login.py';s=p.read_text()
    if 'engineering v3 navigation' not in s:
        p.with_suffix('.before-engineering-v3.py').write_text(s)
        for old in ['page.goto(f"{SHOPPING}/customer/account/login/")','page.goto(f"{REDDIT}/login")','page.goto(f"{SHOPPING_ADMIN}")']:
            s=s.replace(old,old[:-1]+', wait_until="domcontentloaded")')
        for name in ['Sign In','Sign in','Log in']:
            old='        page.get_by_role("button", name="'+name+'").click()'
            new='        # engineering v3 navigation: one submit, wait for document readiness\n        with page.expect_navigation(wait_until="domcontentloaded", timeout=120000):\n            page.get_by_role("button", name="'+name+'").click(no_wait_after=True)'
            s=s.replace(old,new)
        compile(s,str(p),'exec');p.write_text(s)
    print(json.dumps({'status':'future_imports_patched','at':time.time(),'existing_browsers_untouched':True}))

if __name__=='__main__':main()
