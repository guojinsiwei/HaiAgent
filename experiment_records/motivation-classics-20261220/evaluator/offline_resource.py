"""Offline HTTP transport exclusively for public dependency files in the
pinned base repo. Imported only by the isolated official verification parser.
The evaluator, patch, test selectors, result and metric code are unmodified.
"""
import sys,os,re,runpy,hashlib,json
from pathlib import Path
import requests
from urllib.parse import urlsplit

def resource(session, request, **kwargs):
    u=urlsplit(request.url)
    repo=os.environ['OFFLINE_SWE_REPO']
    if not (request.method=='GET' and u.netloc=='raw.githubusercontent.com'
        and u.scheme=='https' and not u.query and not u.fragment
        and u.path.startswith('/'+repo+'/')):
        raise RuntimeError('unexpected parser request')
    revision,rel=u.path.removeprefix('/'+repo+'/').split('/',1)
    if not (re.fullmatch('[a-f0-9]{40}',revision)
        and re.fullmatch(r'(?:ci/requirements/)?environment\.yml|requirements[_a-zA-Z0-9.-]*\.txt',rel)):
        raise RuntimeError('unrecognized public metadata request')
    # The environment revision can be newer than the base commit. Require
    # exact case-sensitive paths fetched from the official repository.
    cache=Path('/opt/dependency-cache')
    lock=json.loads((cache/'lock.json').read_bytes())
    key=revision+'/'+rel
    if key not in lock and key+'.missing' not in lock:
        with open('/logs/metadata.jsonl','a') as log:
            log.write(json.dumps(dict(repo=repo,revision=revision,file=rel,status='missing_revision'))+'\n')
        raise RuntimeError('requested environment revision not available')
    resp=requests.Response()
    resp.status_code=200 if key in lock else 404
    resp._content=(cache/key).read_bytes() if key in lock else b''
    if key in lock and hashlib.sha256(resp._content).hexdigest()!=lock[key]:
        raise ValueError('dependency cache mismatch')
    resp._content_consumed=True
    resp.request=request
    resp.url=request.url
    resp.encoding='utf-8'
    record=dict(repo=repo,revision=revision,file=rel,status=resp.status_code,
                sha256=hashlib.sha256(resp.content).hexdigest())
    with open('/logs/metadata.jsonl','a') as log:log.write(json.dumps(record)+'\n')
    return resp

if __name__=='__main__':
    requests.adapters.HTTPAdapter.send=resource
    sys.argv=sys.argv[1:]
    runpy.run_path(sys.argv[0],run_name='__main__')

