"""AppWorld test_normal forks. Original pinned benchmark server, public data only.
The host accepts only JSON read calls, never candidate Python or shell.
"""
from pathlib import Path
import json, hashlib, os, subprocess, tempfile, re

HERE=Path(__file__).resolve().parent
BASE=Path('/mnt/data3/surf3')
DATA=BASE/'delta2-evo-pilot-20261214/assets/assets/data'
APP=BASE/'dv4-original-retry6-20261219/live/projects/appworld-hld-recuris70-20261020'
IMAGE='sha256:348629f946ca0a77778cb8f7c710e67f5d74bbb11146e3ccd6b1bd6641506f64'
LOCK={'world_server.py':'458a3ee3cb46d0efffa860e854166e20dd8b4aa20b40ae4e015a523e5bc91d48',
      'appworld_guard.py':'c335ad7be0f4581acdd689f066d0e28d2d38a5b4bc643094252b75837eb47d3a'}
APIS={
 'spotify':'show_following_artists show_artist show_playlist_library show_playlist show_album_library show_album show_song_library show_song show_liked_songs show_song_queue show_recommendations show_genres search_songs search_artists show_song_privates show_playlist_privates',
 'simple_note':'search_notes show_note',
 'todoist':'show_projects show_sections show_tasks show_task show_task_comments',
 'phone':'search_text_messages search_contacts show_text_message',
 'venmo':'show_transactions show_transaction',
}
ACTION_HELP=('One read-only simulated AppWorld query as JSON: {"api":"spotify.show_song_library","args":{"page_index":0,"page_limit":5}}. '
    'args are optional, use documented names. {"api":"docs","args":{"name":"spotify.show_playlist"}} returns the public schema. '
    'For lists use zero-based page_index and page_limit up to 5 when available. Optional top-level "fields" selects returned keys. '
    'Logins are automatic. No credentials or state-changing operations. Available calls: '+'; '.join(a+'.{'+k.replace(' ',',')+'}' for a,k in APIS.items()))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def canon(obj):return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False)
def docker(*args,stdin=None,timeout=110):
    r=subprocess.run(['docker',*args],input=stdin,timeout=timeout,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if r.returncode:raise RuntimeError('Docker '+args[0]+': '+r.stderr.decode(errors='replace')[-240:])
    return r.stdout.decode().strip()
def bind(src,dst):return ['--mount',f'type=bind,src={src.resolve()},dst={dst},readonly']
def doc(name):
    app,_,api=name.partition('.')
    if app not in APIS or api not in APIS[app].split():raise ValueError('Unsupported API')
    d=json.loads((DATA/'api_docs/standard'/(app+'.json')).read_bytes())[api]
    if d['method'].upper()!='GET':raise ValueError('Read-only APIs only')
    return d
CHECK="""import urllib.request,json,time
for i in range(85):
    try:
        x=json.load(urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=1))
    except OSError:
        time.sleep(1);continue
    print(json.dumps(x));break"""
RUN="""import urllib.request,json,sys
q=json.dumps({'read_only':True,'code':sys.stdin.read()}).encode()
r=json.load(urllib.request.urlopen('http://127.0.0.1:8080/execute',data=q,timeout=78))
print(json.dumps(r))"""
def scrub(x):
    if isinstance(x,list):return [scrub(z) for z in x]
    if isinstance(x,dict):
        return {k:scrub(v) for k,v in x.items() if k not in ('access_token','token','password','email','phone_number','home_address','payment_card','payment_card_id','link','url')}
    if type(x)==str:
        x=re.sub(r'\S+@\S+','[email]',x)
        x=re.sub(r'https?://\S+','[URL]',x)
    return x
class World:
    def __init__(self,item):
        self.task=item['task'].removeprefix('appworld:')
        self.item=item
        self.server=None
        self.limit=1600
        self.logged=set()
    def __enter__(self):
        if not re.fullmatch('[a-z0-9]{7}_[1-3]',self.task):raise ValueError('invalid task')
        assert self.task in {t.strip().split(':')[0] for t in (DATA/'datasets/test_normal.txt').read_text().splitlines()}
        assert all(sha(APP/k)==v for k,v in LOCK.items())
        assert (DATA/'version.txt').read_text().strip()=='0.1.0'
        spec=DATA/'tasks'/self.task/'specs.json'
        self.sha=sha(spec)
        if 'spec' in self.item:assert self.item['spec']==self.sha
        if 'image_id' in self.item:assert self.item['image_id']==IMAGE
        self.goal=json.loads(spec.read_bytes())['instruction']
        mounts=[]
        for p in ['api_docs','base_dbs','version.txt',f'tasks/{self.task}/dbs',f'tasks/{self.task}/specs.json']:
            mounts.extend(bind(DATA/p,'/appworld/data/'+p))
        for k in LOCK:mounts.extend(bind(APP/k,'/'+k))
        try:
            self.server=docker('run','--rm','--detach','--pull','never','--network','none','--read-only',
                '--user',f'{os.getuid()}:{os.getgid()}','--cap-drop','ALL','--security-opt','no-new-privileges',
                '--pids-limit','256','--memory','3g','--cpus','2','-e','HOME=/tmp','-e','PYTHONDONTWRITEBYTECODE=1',
                '--tmpfs','/tmp:rw,nosuid,nodev,size=600m,mode=1777',
                '--tmpfs','/appworld/experiments:rw,nosuid,nodev,size=800m,mode=1777',
                '--label','study=motivation-formal-20261219-app',*mounts,IMAGE,'python','-u','/world_server.py',self.task)
            if not re.fullmatch('[a-f0-9]{64}',self.server):raise RuntimeError('no container id')
            z=json.loads(docker('exec',self.server,'python','-c',CHECK,timeout=100))
            assert z['task']==self.task and z['ready'] and z['ground_truth_loaded'] is False
            return self
        except BaseException:
            self.close();raise
    def close(self):
        if self.server and re.fullmatch('[0-9a-f]{64}',self.server):
            subprocess.run(['docker','stop','--time','2',self.server],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=22)
        self.server=None
    def __exit__(self,*exc):self.close()
    def step(self,action):
        try:
            if len(action)>1800:raise ValueError('Action too long')
            obj=json.loads(action)
            if not isinstance(obj,dict) or set(obj)-{'api','args','fields'}:raise ValueError('Expected api,args,fields JSON')
            name=obj['api'];args=obj.get('args',{});fields=obj.get('fields',[])
            if type(name)!=str or type(args)!=dict or type(fields)!=list or not all(type(s)==str for s in fields):raise ValueError('Invalid parameter type')
            if name=='docs':
                d=doc(args['name'])
                return canon(dict(parameters=[(x['name'],x['required'],x['description'][:70]) for x in d['parameters'] if x['name']!='access_token'],response=scrub(d['response_schemas']['success'])))[:self.limit]
            d=doc(name);app,api=name.split('.')
            opts={x['name'] for x in d['parameters'] if x['name']!='access_token'}
            req={x['name'] for x in d['parameters'] if x['name']!='access_token' and x['required']}
            if set(args)-opts or req-set(args):raise ValueError('Parameters: '+','.join(sorted(opts))+'; required: '+','.join(sorted(req)))
            if any(type(v) not in (str,int,bool,float) for v in args.values()):raise ValueError('Expected scalar inputs')
            if 'page_limit' in args and (type(args['page_limit'])!=int or not 1<=args['page_limit']<=5):raise ValueError('page_limit: 1..5')
        except (ValueError,TypeError,KeyError,AttributeError) as e:return 'Invalid query: '+str(e)[:160]
        prefix='import json\n'
        if app not in self.logged:
            field='phone_number' if app=='phone' else 'email'
            prefix+=("creds={v['account_name']:v['password'] for v in apis.supervisor.show_account_passwords()}\n"
                     f"tk_{app}=apis.{app}.login(username=apis.supervisor.show_profile()['{field}'],password=creds['{app}'])['access_token']\n")
        kw='access_token=tk_'+app+',' if any(x['name']=='access_token' for x in d['parameters']) else ''
        code=prefix+f"print(json.dumps(apis.{app}.{api}({kw}**{args!r}),default=str))"
        response=json.loads(docker('exec','-i',self.server,'python','-c',RUN,stdin=code.encode(),timeout=91))
        guard=response['guard']
        if not guard.get('read_only') or guard['revision'] or guard['submitted']:raise RuntimeError('unexpected world mutation')
        raw=response.get('output','').strip()
        if not raw or raw.startswith('Execution failed.') or response.get('error'):
            return 'Query rejected by API. Check arguments with docs.'
        try:v=scrub(json.loads(raw))
        except ValueError:return 'Invalid response from API. Try a smaller page.'
        self.logged.add(app)
        def select(row):return {k:row[k] for k in fields if k in row} if fields and isinstance(row,dict) else row
        text=canon([select(r) for r in v] if isinstance(v,list) else select(v))
        return text if len(text)<=self.limit else text[:self.limit-21]+'... [output clipped]'
def open_branch(item):return World(item)
