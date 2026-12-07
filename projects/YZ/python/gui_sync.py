"""Read-only post-action synchronization for screenshot-only environments."""
import base64,hashlib,io,json,time
from dataclasses import dataclass
from pathlib import Path
from PIL import Image,ImageChops,ImageStat
from .observation import valid_image
from .ui_interruptions import ScreenOCR

@dataclass
class SyncPolicy:
    interval:float=.4
    min_wait:float=1.2
    unchanged_grace:float=2.4
    stable_samples:int=3
    max_wait:float=12
    mean_threshold:float=.003
    tile_threshold:float=.018

def difference(a,b):
    with Image.open(io.BytesIO(a)) as im:first=im.convert('RGB')
    with Image.open(io.BytesIO(b)) as im:second=im.convert('RGB')
    if first.size!=second.size:return {'mean':1.,'max_tile':1.,'resized':True}
    # Same resolution for all images; tile maxima retain small spinners/dialogs.
    diff=ImageChops.difference(first.resize((320,240)),second.resize((320,240)))
    mean=sum(ImageStat.Stat(diff).mean)/765
    maximum=max(sum(ImageStat.Stat(diff.crop((x,y,x+20,y+20))).mean)/765
        for y in range(0,240,20) for x in range(0,320,20))
    return {'mean':mean,'max_tile':maximum,'resized':False}

def agent_observation(obs):
    """Relay synchronized frames intact; never re-read and erase the sidecar."""
    return {key:obs[key] for key in ('screenshot','observation_sync','transient_keyframes') if key in obs}

def screenshot_reader(env):
    reader=getattr(getattr(env,'controller',None),'get_screenshot',None) or getattr(env,'get_screenshot',None)
    if not callable(reader):raise RuntimeError('GUI synchronization requires a read-only screenshot endpoint')
    return reader

class ObservationGate:
    def __init__(self,config,directory=None,*,clock=time.monotonic,sleep=time.sleep,ocr=None):
        options=config.get('gui_sync',{})
        self.enabled=config.get('mode','suz')=='suz' and options.get('enabled',False)
        self.policy=SyncPolicy(**{k:v for k,v in options.items() if k in SyncPolicy.__dataclass_fields__})
        p=self.policy
        if not (0<p.interval<=p.min_wait<=p.unchanged_grace<=p.max_wait and 2<=p.stable_samples<=20 and
                0<=p.mean_threshold<1 and 0<=p.tile_threshold<1):raise ValueError('invalid GUI synchronization policy')
        self.clock,self.sleep=clock,sleep;self.directory=Path(directory) if directory else None
        self.keep_keyframes=options.get('keyframes',False)
        self.ocr=ocr if ocr is not None else ScreenOCR(options.get('ocr',{}));self.serial=0
    def observe(self,env,obs,*,previous=None,phase='after_action'):
        if not self.enabled:return obs
        reader=screenshot_reader(env);start=self.clock();p=self.policy
        last=None;run=0;samples=0;errors=0;changed=previous is None;metrics=None
        # Never trust the step-returned screenshot as a fresh sample.
        latest=None;ocr_result={};reason='sampling_window_elapsed';last_capture=None
        captures={}
        def retain(raw):
            if not self.keep_keyframes:return
            digest=hashlib.sha256(raw).hexdigest()
            if digest in captures:return
            captured=self.clock()-start
            row={'source_sha256':digest,'offset_seconds':round(captured,4),
                'ocr_text':'','base64':base64.b64encode(raw).decode()}
            captures[digest]=row
            if self.directory:
                folder=self.directory/'sampled-frames';folder.mkdir(parents=True,exist_ok=True)
                target=folder/(digest+'.png')
                if not target.exists():target.write_bytes(raw)
                with (folder/'index.jsonl').open('a',encoding='utf-8') as stream:
                    stream.write(json.dumps({k:v for k,v in row.items() if k!='base64'}|{'sequence':self.serial+1,'phase':phase})+'\n')
        while True:
            try:
                raw=reader()
                if not valid_image(raw):raise ValueError('invalid screenshot')
                latest=raw;last_capture=self.clock();samples+=1;retain(raw)
                if previous is not None and not changed:
                    movement=difference(previous,raw)
                    changed=movement['mean']>p.mean_threshold or movement['max_tile']>p.tile_threshold
                if last is not None:
                    metrics=difference(last,raw)
                    quiet=metrics['mean']<=p.mean_threshold and metrics['max_tile']<=p.tile_threshold
                    run=run+1 if quiet else 1
                else:run=1
                last=raw
            except Exception as exc:
                # Read-only recovery never repeats the already executed GUI action.
                if not isinstance(exc,(OSError,ValueError,RuntimeError,TimeoutError)):raise
                errors+=1;run=0
            elapsed=self.clock()-start
            eligible=latest is not None and run>=p.stable_samples and elapsed>= (p.min_wait if changed else p.unchanged_grace)
            if eligible:
                ocr_result=self.ocr.inspect(latest)
                if not ocr_result.get('loading_hint'):
                    # OCR costs time. Recheck the frame before returning OCR/current-state hints.
                    try:
                        confirm=reader()
                        if not valid_image(confirm):raise ValueError('invalid final screenshot')
                        samples+=1;last_capture=self.clock();retain(confirm);check=difference(latest,confirm)
                        if check['mean']>p.mean_threshold or check['max_tile']>p.tile_threshold:
                            latest=last=confirm;run=1;ocr_result={}
                        else:
                            latest=confirm;reason='visually_stable';break
                    except (OSError,ValueError,RuntimeError,TimeoutError):errors+=1;run=0
            if self.clock()-start>=p.max_wait:break
            self.sleep(min(p.interval,max(0,p.max_wait-(self.clock()-start))))
        if latest is None:raise RuntimeError('No valid fresh screenshot after read-only synchronization; GUI action was not replayed')
        # Only attach OCR hints to the exact image they describe. Do not OCR unboundedly.
        digest=hashlib.sha256(latest).hexdigest()
        if ocr_result.get('source_sha256')!=digest:
            ocr_result={'status':'not_current','source':'cpu_screenshot_ocr','interruptions':[],'loading_hint':False}
        self.serial+=1
        record={'sequence':self.serial,'phase':phase,'reason':reason,'visual_stable':reason=='visually_stable',
            'application_ready':'unverified','samples':samples,'read_errors':errors,
            'elapsed_seconds':round(self.clock()-start,4),'screenshot_age_seconds':round(self.clock()-(last_capture or start),4),
            'changed_since_action':changed,'source_sha256':digest,'last_difference':metrics,
            'loading_hint':ocr_result.get('loading_hint',False),'ocr_status':ocr_result.get('status'),
            'interruptions':ocr_result.get('interruptions',[]),'automatic_gui_actions':0}
        if self.directory:
            self.directory.mkdir(parents=True,exist_ok=True)
            with (self.directory/'observation-events.jsonl').open('a',encoding='utf-8') as stream:stream.write(json.dumps(record,ensure_ascii=False)+'\n')
        for row in captures.values():
            if row['source_sha256']!=digest:
                row['ocr_text']=self.ocr.inspect(base64.b64decode(row['base64'])).get('text','')
        return {**obs,'screenshot':latest,'observation_sync':record,'transient_keyframes':[v for k,v in captures.items() if k!=digest]}
    def step(self,env,action,obs):
        if action in ('DONE','FAIL'):return env.step(action,pause=0)
        new,reward,done,info=env.step(action,pause=0 if self.enabled else 2)
        if self.enabled:new=self.observe(env,new,previous=obs.get('screenshot'))
        return new,reward,done,info
