"""Confirm the benchmark session after one login submission, using GETs only."""
import json,time
from pathlib import Path
from urllib.parse import urlsplit

def wait_for_shopping_login(login_page,context,base_url,directory,timeout=900,poll_interval=5):
    from playwright.sync_api import Error as BrowserError
    out=Path(directory);deadline=time.monotonic()+timeout;checks=[]
    probe=context.new_page()
    def save(passed):
        (out/'shopping-login.json').write_text(json.dumps({'passed':passed,'authenticated':passed,'model_calls':0,
            'verification':'account-page-heading-and-visible-sign-out','checks':checks},indent=2))
    try:
        while time.monotonic()<deadline:
            check={'elapsed_seconds':round(timeout-(deadline-time.monotonic()),2)}
            try:
                # A separate tab leaves an in-flight login POST untouched.
                response=probe.goto(base_url.rstrip('/')+'/customer/account/',wait_until='domcontentloaded',
                    timeout=max(1,min(60000,int((deadline-time.monotonic())*1000))))
                path=urlsplit(probe.url).path.rstrip('/');check.update(path=path,status=response.status if response else None)
                account=path=='/customer/account'
                heading=probe.get_by_role('heading',name='My Account',exact=True).is_visible() if account else False
                logout=probe.get_by_role('link',name='Sign Out',exact=True)
                signed_in=any(logout.nth(i).is_visible() for i in range(logout.count())) if account else False
                check.update(account_page=account,account_heading=heading,visible_sign_out=signed_in)
                if response and response.status<400 and account and heading and signed_in:
                    checks.append(check);probe.screenshot(path=str(out/'shopping-login-confirmed.png'));save(True);return
            except BrowserError as exc:
                # Navigation/context changes during a slow redirect are observed,
                # without resubmitting login or synthesizing session cookies.
                check['error']=type(exc).__name__
            checks.append(check);save(False)
            time.sleep(min(poll_interval,max(0,deadline-time.monotonic())))
        try:probe.screenshot(path=str(out/'shopping-login-failed.png'))
        except BrowserError:pass
        raise TimeoutError('Shopping authenticated account page not confirmed; see shopping-login.json')
    finally:
        probe.close()
