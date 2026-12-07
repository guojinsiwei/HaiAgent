"""Bounded fresh session submissions only after the previous POST settles."""
import json,time
from pathlib import Path
from urllib.parse import urlsplit
from browser_evidence import RequestDrain

def login_shopping(page,context,url,directory,attempts=3):
    out=Path(directory);events=[];tracker=RequestDrain(context)
    for attempt in range(attempts):
        page.goto(url+'/customer/account/login/',wait_until='domcontentloaded',timeout=300000)
        page.get_by_label('Email',exact=True).fill('emma.lopez@gmail.com')
        page.get_by_label('Password',exact=True).fill('Password.123')
        page.get_by_role('button',name='Sign In',exact=True).click(no_wait_after=True)
        tracker.wait(out,timeout=600)
        probe=context.new_page()
        try:
            response=probe.goto(url+'/customer/account/',wait_until='domcontentloaded',timeout=300000)
            account=urlsplit(probe.url).path.rstrip('/')=='/customer/account'
            heading=account and probe.get_by_role('heading',name='My Account',exact=True).is_visible()
            logout=probe.get_by_role('link',name='Sign Out',exact=True)
            signed=account and any(logout.nth(i).is_visible() for i in range(logout.count()))
            passed=bool(response and response.status<400 and heading and signed)
            events.append(dict(attempt=attempt+1,passed=passed,status=response.status if response else None,path=urlsplit(probe.url).path))
            (out/'shopping-login.json').write_text(json.dumps(dict(passed=passed,model_calls=0,attempts=events),indent=2))
            probe.screenshot(path=str(out/('shopping-login-'+str(attempt+1)+'.png')))
            if passed:return
        finally:probe.close()
        page.wait_for_timeout(2000*(attempt+1))
    raise TimeoutError('Shopping authentication failed after settled fresh submissions')
