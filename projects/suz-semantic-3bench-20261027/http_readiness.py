"""Read-only frontend readiness through a loopback port, with same-origin cookies."""
import hashlib,time
from http.cookies import SimpleCookie
from urllib.parse import urljoin,urlsplit
import requests

def wait_reddit_login(port,host='reddit',timeout=300):
 deadline=time.monotonic()+timeout;history=[]
 while time.monotonic()<deadline:
  logical='http://'+host+'/login';cookies={}
  try:
   for _ in range(7):
    parts=urlsplit(logical)
    if parts.scheme!='http' or parts.hostname!=host:raise RuntimeError('Unexpected cross-origin frontend redirect')
    path=parts.path or '/'
    if parts.query:path+='?'+parts.query
    headers={'Host':host}
    if cookies:headers['Cookie']='; '.join(k+'='+v for k,v in cookies.items())
    remaining=deadline-time.monotonic()
    if remaining<=0:raise TimeoutError('Frontend readiness deadline')
    response=requests.get('http://127.0.0.1:'+str(port)+path,headers=headers,allow_redirects=False,timeout=min(20,remaining))
    for line in response.raw.headers.getlist('Set-Cookie'):
     parsed=SimpleCookie();parsed.load(line)
     for key,value in parsed.items():cookies[key]=value.value
    history.append(dict(status=response.status_code,bytes=len(response.content),path=parts.path))
    if response.status_code in [301,302,303,307,308] and response.headers.get('Location'):
     logical=urljoin(logical,response.headers['Location']);continue
    text=response.text
    form=response.status_code==200 and (('Username' in text and 'Password' in text) or ('_username' in text and '_password' in text))
    if form:return dict(passed=True,status=200,login_form_ready=True,body_sha256=hashlib.sha256(response.content).hexdigest(),responses=history,model_calls=0,cookies_logged=False)
    break
  except (requests.RequestException,OSError,TimeoutError) as exc:history.append(dict(error=type(exc).__name__))
  time.sleep(3)
 raise RuntimeError('Reddit login frontend not ready after same-origin cookie redirects: '+str(history[-8:]))
