"""Offline Qwen sampling. No internet, prompts and raw outputs are private per physical request."""
from pathlib import Path as P
import time,hashlib,json,os,uuid,sys,importlib.metadata
from datetime import datetime,timezone
R=P(__file__).resolve().parent
MODEL='qwen2.5-coder:3b'
WEIGHT='4a188102020e9c9530b687fd6400f775c45e90a0d7baafe65bd0a36963fbb7ba'
def sha(p):
    with P(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def now():return datetime.now(timezone.utc).isoformat()
def read(p):return json.loads(P(p).read_bytes())
def save(p,x):
    p=P(p);p.parent.mkdir(exist_ok=True,parents=True)
    q=p.with_suffix('.tmp-'+str(os.getpid()))
    q.write_text(json.dumps(x,sort_keys=True,ensure_ascii=False,allow_nan=False))
    os.replace(q,p)
def safe(s):
    return s.replace('<|','< |').replace('|>','| >')
class Model:
    def __init__(self):
        import llama_cpp as ll
        assert ll.__version__=='0.3.16'
        f=R/'model/qwen.gguf'
        assert sha(f)==WEIGHT
        self.model=ll.Llama(model_path=str(f),n_ctx=8192,n_threads=4,n_threads_batch=5,n_batch=512,n_gpu_layers=0,verbose=False,seed=42)
        m=self.model.metadata
        assert m['general.architecture']=='qwen2'
        self.identity=dict(provider='self-hosted CPU',endpoint='llama.cpp in-process',runtime='llama-cpp-python/'+ll.__version__,requested_model=MODEL,loaded_model=m.get('general.name'),backend_revision=WEIGHT,weight_sha256=WEIGHT,backend_fingerprint=sha(P(ll.__file__).parent/'lib/libllama.so'),returned_model=None,snapshot=None)
        self.cache={}
    def tokens(self,p):
        return self.model.tokenize(p.encode(),add_bos=False,special=True)
    def query(self,prompt,t,seed,folder,record,limit=100,grammar=None):
        folder=P(folder)
        key=digest([prompt,t,seed,limit,record,WEIGHT,grammar])
        if (folder/'accepted.json').exists():
            x=read(folder/'accepted.json')
            assert x['key']==key
            return x['output']
        uid=uuid.uuid4().hex
        log=folder/uid
        n=len(self.tokens(prompt))
        assert n+limit<8192,('context overflow',n)
        cfg=dict(max_tokens=limit,temperature=float(t),seed=int(seed),top_k=0,top_p=1.,min_p=0.,repeat_penalty=1.,stop=['<|im_end|>','<|im_start|>','\n'],echo=False)
        meta=dict(self.identity,**record,physical_id=uid,started=now(),prompt_tokens=n,params=cfg,grammar=grammar,key=key,prompt=prompt)
        save(log/'request.json',meta)
        try:
            self.model.reset()
            import llama_cpp as ll
            g=ll.LlamaGrammar.from_string(grammar,verbose=False) if grammar else None
            out=self.model.create_completion(prompt=self.tokens(prompt),grammar=g,**cfg)
            assert out['usage']['prompt_tokens']==n
            text=out['choices'][0]['text'].strip()
            save(log/'result.json',dict(finished=now(),physical_id=uid,returned_model=out.get('model'),snapshot=out.get('model_version'),system_fingerprint=out.get('system_fingerprint'),response=out))
            save(folder/'accepted.json',dict(key=key,output=text,physical_id=uid))
            return text
        except BaseException as e:
            save(log/'error.json',dict(finished=now(),kind=type(e).__name__,message=str(e)[:300]))
            raise
def chat(sysmsg,user):
    return '<|im_start|>system\n'+safe(sysmsg)+'<|im_end|>\n<|im_start|>user\n'+safe(user)+'<|im_end|>\n<|im_start|>assistant\n'
if __name__=='__main__':
    os.umask(0o077)
    m=Model()
    print(m.identity,flush=True)
    path=R/'check'/str(time.time_ns())
    p=chat('Answer on one line.','Name a fruit and an animal.')
    t0=time.time()
    for i,t in enumerate([0.3,0.3,1.0,1.0]):
        print(t,m.query(p,t,151,path/str(i),dict(role='smoke',experiment='check',task='example'),22),flush=True)
    print(time.time()-t0,flush=True)

