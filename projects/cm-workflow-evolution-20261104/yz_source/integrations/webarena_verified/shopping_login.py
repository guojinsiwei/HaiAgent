"""Submit login once, then confirm the session with bounded read-only requests."""
import json,time
from pathlib import Path
from urllib.parse import urlsplit
try:
    from .browser_evidence import RequestDrain
except ImportError:
    from browser_evidence import RequestDrain

def wait_for_shopping_login(page,context,url,directory,timeout=600,poll_interval=.5):
    out=Path(directory);out.mkdir(parents=True,exist_ok=True)
    deadline=time.monotonic()+timeout;events=[];probe=context.new_page()
    try:
        while time.monotonic()<deadline:
            remaining=max(.001,deadline-time.monotonic())
            try:
                response=probe.goto(url+'/customer/account/',wait_until='domcontentloaded',timeout=max(1,int(min(20,remaining)*1000)))
                account=urlsplit(probe.url).path.rstrip('/')=='/customer/account'
                heading=account and probe.get_by_role('heading',name='My Account',exact=True).is_visible()
                logout=probe.get_by_role('link',name='Sign Out',exact=True)
                signed=account and any(logout.nth(i).is_visible() for i in range(logout.count()))
                passed=bool(response and response.status<400 and heading and signed)
                events.append(dict(authenticated=passed,status=response.status if response else None,path=urlsplit(probe.url).path))
            except Exception as exc:
                passed=False;events.append(dict(authenticated=False,error=type(exc).__name__))
            (out/'shopping-login.json').write_text(json.dumps(dict(authenticated=passed,passed=passed,model_calls=0,attempts=events,login_resubmitted=False),indent=2))
            if passed:
                probe.screenshot(path=str(out/'shopping-login-confirmed.png'))
                return
            time.sleep(min(poll_interval,max(0,deadline-time.monotonic())))
    finally:
        probe.close()
    raise TimeoutError('Shopping authentication not confirmed before deadline')

def login_shopping(page,context,url,directory,attempts=3):
    # attempts is retained for the existing worker API; no POST is repeated.
    out=Path(directory);out.mkdir(parents=True,exist_ok=True);tracker=RequestDrain(context)
    page.goto(url+'/customer/account/login/',wait_until='domcontentloaded',timeout=300000)
    page.get_by_label('Email',exact=True).fill('emma.lopez@gmail.com')
    page.get_by_label('Password',exact=True).fill('Password.123')
    page.get_by_role('button',name='Sign In',exact=True).click(no_wait_after=True)
    tracker.wait(out,timeout=600)
    return wait_for_shopping_login(page,context,url,out)
