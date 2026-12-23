"""An isolated loopback-only Ollama instance using an already installed GGUF."""
import contextlib,hashlib,http.client,json,os,pathlib,socket,subprocess,time,shutil,tempfile
from datetime import datetime,timezone
P=pathlib.Path
HERE=P(__file__).resolve().parent
BASE=P.home()/'.ollama/models'
EXE=P.home()/'AppData/Local/Programs/Ollama/ollama.exe'
MODEL='qwen2.5-coder:3b'
WEIGHT='4a188102020e9c9530b687fd6400f775c45e90a0d7baafe65bd0a36963fbb7ba'
def now():return datetime.now(timezone.utc).isoformat()
def hashfile(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
@contextlib.contextmanager
def runtime():
    manifest=BASE/'manifests/registry.ollama.ai/library/qwen2.5-coder/3b'
    assert json.loads(manifest.read_bytes())['layers'][0]['digest']=='sha256:'+WEIGHT
    assert hashfile(BASE/'blobs'/('sha256-'+WEIGHT))==WEIGHT
    with socket.socket() as s:
        s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    addr='127.0.0.1:'+str(port)
    scratch=tempfile.TemporaryDirectory(prefix="v4-offline-",dir=HERE,ignore_cleanup_errors=True)
    models=P(scratch.name)/'models'
    dest=models/manifest.relative_to(BASE)
    dest.parent.mkdir(parents=True);shutil.copyfile(manifest,dest)
    (models/'blobs').mkdir()
    data=json.loads(manifest.read_bytes())
    for layer in [data['config'],*data['layers']]:
        name=layer['digest'].replace(':','-')
        assert name.startswith('sha256-') and len(name)==71 and all(c in '0123456789abcdef' for c in name[7:])
        shutil.copyfile(BASE/'blobs'/name,models/'blobs'/name)
    env=dict(os.environ,OLLAMA_HOST=addr,OLLAMA_MODELS=str(models),OLLAMA_NO_CLOUD='1',OLLAMA_NUM_PARALLEL='1',OLLAMA_MAX_LOADED_MODELS='1',OLLAMA_KEEP_ALIVE='1m')
    def call(path,data=None):
        c=http.client.HTTPConnection('127.0.0.1',port,timeout=120)
        try:
            c.request('GET' if data is None else 'POST','/api/'+path,None if data is None else json.dumps(data),{'Content-Type':'application/json'})
            r=c.getresponse();obj=json.loads(r.read())
            if r.status!=200:raise RuntimeError((r.status,str(obj)[:210]))
            return obj
        finally:c.close()
    p=subprocess.Popen([str(EXE),'serve'],env=env,creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            if p.poll()!=None:raise RuntimeError('private Ollama startup failed')
            try:ver=call('version')['version'];break
            except OSError:time.sleep(.25)
        else:raise RuntimeError('no local service')
        runtime_id=hashfile(manifest)
        assert any(x['name']==MODEL and x['digest']==runtime_id for x in call('tags')['models'])
        metadata=dict(provider='local Ollama',endpoint='http://'+addr+'/api/generate',runtime=ver,manifest=runtime_id,weight_sha256=WEIGHT,requested=MODEL)
        yield call,metadata
    finally:
        if p.poll() is None:
            try:call('generate',dict(model=MODEL,keep_alive=0,stream=False))
            except Exception:pass
            p.terminate();p.wait(timeout=10)
        scratch.cleanup()
def query(prompt,seed,temp=1.0,n=1):
    return dict(model=MODEL,raw=True,stream=False,keep_alive='2m',logprobs=True,top_logprobs=20,
            prompt='<|im_start|>system\nYou assist with terminal tasks. Follow the requested answer format.<|im_end|>\n<|im_start|>user\n'+prompt+'<|im_end|>\n<|im_start|>assistant\n',
            options=dict(temperature=temp,top_k=0,top_p=1.0,min_p=0.0,repeat_penalty=1.0,num_predict=n,num_ctx=2048,num_thread=5,seed=seed))
if __name__=='__main__':
    with runtime() as (call,meta):
        for t in [1.0,0.3]:
            q=query('Choose the most useful first step to locate a file. Respond with one letter only.\nA. ls\nB. pwd\nC. echo\nD. cat\nE. find\nF. stat\nAnswer:',42,t)
            entry={'experiment':'smoke','task':'file example','role':'proposal','request':q,'time':now(),**meta}
            a=call('generate',q);a.pop('context',None)
            entry.update(response=a,finished=now())
            with (HERE/'smoke.jsonl').open('a',encoding='utf8') as f:print(json.dumps(entry),file=f)
            print(meta['runtime'],a.get('model'),t,a.get('response'),a.get('prompt_eval_duration'),a.get('eval_duration'),[(r['token'],round(r['logprob'],3)) for r in (a.get('logprobs') or [{}])[0].get('top_logprobs',[])][:12],flush=True)
