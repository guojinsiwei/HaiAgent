"""Screenshot-only MiniWoB bridge. Only statically validated mouse/key calls execute."""
import ast,io
from PIL import Image
from .gui_normalize import validate_actions

KEYS={'ctrl':'Control','ctrlleft':'Control','ctrlright':'Control','shift':'Shift','alt':'Alt','enter':'Enter','return':'Enter','tab':'Tab','esc':'Escape','escape':'Escape','backspace':'Backspace','delete':'Delete','space':'Space','up':'ArrowUp','down':'ArrowDown','left':'ArrowLeft','right':'ArrowRight','home':'Home','end':'End','pageup':'PageUp','pagedown':'PageDown'}
def key(k):return KEYS.get(k.lower(),k)

class CoordinateActions:
    def __init__(self,scale=1.5):self.scale=scale;self.x=0;self.y=0;self.clipboard=''
    def translate(self,action):
        if action in ('WAIT','DONE','FAIL'):return 'page.wait_for_timeout(500)' if action=='WAIT' else 'pass'
        actions=validate_actions([action]);lines=[]
        for code in actions:
            for statement in ast.parse(code).body:
                c=statement.value;name=c.func.attr;module=c.func.value.id
                args=[ast.literal_eval(a) for a in c.args];kw={k.arg:ast.literal_eval(k.value) for k in c.keywords}
                def arg(i,k,default=None):return args[i] if len(args)>i else kw.get(k,default)
                if module=='pyperclip' and name=='copy':self.clipboard=arg(0,'text');continue
                if name=='sleep':lines.append(f'page.wait_for_timeout({min(30,arg(0,"seconds",0))*1000!r})');continue
                if name in ('write','typewrite'):lines.append(f'page.keyboard.insert_text({arg(0,"message")!r})');continue
                if name in ('press','hotkey','keyDown','keyUp'):
                    if name=='hotkey':
                        keys=[key(k) for k in args]
                        if keys==['Control','v'] and self.clipboard:lines.append(f'page.keyboard.insert_text({self.clipboard!r})')
                        else:lines.append(f'page.keyboard.press({"+".join(keys)!r})')
                    else:
                        keys=arg(0,'keys' if name=='press' else 'key');keys=keys if isinstance(keys,list) else [keys]
                        for _ in range(int(kw.get('presses',1))):
                            for k in keys:lines.append(f'page.keyboard.{"press" if name=="press" else "down" if name=="keyDown" else "up"}({key(k)!r})')
                    continue
                if name in ('scroll','vscroll','hscroll'):
                    amount=-arg(0,'clicks',0)*100;lines.append(f'page.mouse.wheel({amount if name=="hscroll" else 0}, {0 if name=="hscroll" else amount})');continue
                if name in ('click','doubleClick','tripleClick','rightClick','middleClick','moveTo','moveRel','dragTo','dragRel','mouseDown','mouseUp'):
                    x,y=arg(0,'x',self.x),arg(1,'y',self.y)
                    if name in ('moveRel','dragRel'):x=self.x+arg(0,'xOffset',0);y=self.y+arg(1,'yOffset',0)
                    self.x,self.y=x,y;px,py=x/self.scale,y/self.scale
                    button=kw.get('button',{'rightClick':'right','middleClick':'middle'}.get(name,'left'))
                    if name.startswith('drag'):
                        lines.extend([f'page.mouse.down(button={button!r})',f'page.mouse.move({px!r},{py!r},steps=10)',f'page.mouse.up(button={button!r})'])
                    elif name in ('moveTo','moveRel'):lines.append(f'page.mouse.move({px!r},{py!r})')
                    elif name in ('mouseDown','mouseUp'):lines.extend([f'page.mouse.move({px!r},{py!r})',f'page.mouse.{"down" if name=="mouseDown" else "up"}(button={button!r})'])
                    else:lines.append(f'page.mouse.click({px!r},{py!r},button={button!r},click_count={kw.get("clicks",{"doubleClick":2,"tripleClick":3}.get(name,1))!r})')
                    continue
                raise ValueError('Unsupported browser coordinate action: '+name)
        return '\n'.join(lines) or 'pass'

def png(array):
    out=io.BytesIO();Image.fromarray(array).save(out,format='PNG');return out.getvalue()

class MiniwobEnvironment:
    def __init__(self,task_name,seed):
        import gymnasium as gym
        import browsergym.miniwob
        self.env=gym.make('browsergym/miniwob.'+task_name,headless=True,action_mapping=lambda x:x)
        self.seed=seed;self.mapper=CoordinateActions();self.score=0;self.done=False;self.controller=self
    def reset(self,task_config):
        obs,_=self.env.reset(seed=self.seed)
        self.mapper.scale=getattr(self.env.unwrapped.page,'_bgym_scale_factor',1)
        task_config['instruction']=obs['goal']
        return {'screenshot':png(obs['screenshot'])}
    def step(self,action,pause=0):
        obs,reward,terminated,truncated,info=self.env.step(self.mapper.translate(action))
        if obs.get('last_action_error'):raise RuntimeError('Browser action failed: '+obs['last_action_error'])
        self.score=float(reward);self.done=bool(terminated or truncated)
        return {'screenshot':png(obs['screenshot'])},0,self.done,{}
    def get_screenshot(self):
        from browsergym.core.observation import extract_screenshot
        return png(extract_screenshot(self.env.unwrapped.page))
    def evaluate(self):return self.score
    def close(self):self.env.close()
