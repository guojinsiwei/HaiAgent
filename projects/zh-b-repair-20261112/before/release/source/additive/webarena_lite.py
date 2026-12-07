"""Screenshot/GUI bridge to the pinned official VAB WebArena-Lite environment.

Backend leases, URL rewriting and login snapshots belong to the host launcher.
Only screenshots enter the agent; official observations stay in scorer evidence.
No generated script, locator, DOM or direct HTTP action can reach the browser.
"""
import ast
import copy
import io
from pathlib import Path
import time

from .actions import normalize_action


class WebArenaLiteEnvironment:
    live=True

    def __init__(self, config_file, *, environment=None, actions=None, evaluator=None):
        if environment is None:
            from browser_env import ScriptBrowserEnv
            from browser_env import actions as official_actions
            from evaluation_harness.evaluators import evaluator_router
            environment=ScriptBrowserEnv(headless=True,observation_type='image',
                viewport_size={'width':1280,'height':720},sleep_after_execution=.5)
            actions=official_actions
            evaluator=evaluator_router(str(config_file))
        self.env,self.actions,self.evaluator=environment,actions,evaluator
        self.config_file=Path(config_file)
        self.trajectory=[];self.position=(0,0);self.clipboard='';self.finished=False

    def _screen(self, observation):
        from PIL import Image
        raw=observation['image']
        if isinstance(raw,bytes):
            Image.open(io.BytesIO(raw)).verify();return {'screenshot':raw}
        image=Image.fromarray(raw);buf=io.BytesIO();image.save(buf,format='PNG')
        return {'screenshot':buf.getvalue()}

    def reset(self, **kwargs):
        observation,info=self.env.reset(options={'config_file':str(self.config_file)})
        self.trajectory=[{'observation':observation,'info':info}]
        return self._screen(observation)

    def finish(self, action):
        if self.finished:raise RuntimeError('terminal action already submitted')
        self.trajectory.append(self.actions.create_stop_action(action.get('answer','')))
        self.finished=True

    def step(self, code, pause=.5):
        if self.finished:raise RuntimeError('episode already terminal')
        if code in ('DONE','FAIL'):
            self.finish({'type':code.lower()})
            return self._screen(self.trajectory[-2]['observation']),0,True,{}
        action=self.actions.create_none_action()
        if code!='WAIT':
            canonical=normalize_action(code)
            if len(canonical)!=1:raise ValueError('one GUI action required')
            node=ast.parse(canonical[0]).body[0].value
            # The production literal gate already rejected generated programs.
            method=node.func.attr;values=[ast.literal_eval(x) for x in node.args]
            kw={x.arg:ast.literal_eval(x.value) for x in node.keywords}
            signatures={'click':['x','y','clicks','interval','button','duration'],
                'doubleClick':['x','y','interval','button','duration'],'moveTo':['x','y','duration'],
                'dragTo':['x','y','duration','button'],'press':['keys','presses','interval'],
                'write':['message','interval'],'scroll':['clicks','x','y'],
                'sleep':['seconds'],'copy':['text']}
            if method=='hotkey':kw['keys']=values
            else:kw={**dict(zip(signatures[method],values)),**kw}
            page=self.env.page
            if method in ('click','doubleClick','moveTo','dragTo'):
                x,y=kw.get('x',self.position[0]),kw.get('y',self.position[1])
                if method=='moveTo':page.mouse.move(x,y)
                elif method=='dragTo':
                    page.mouse.down(button=kw.get('button','left'))
                    try:page.mouse.move(x,y,steps=10)
                    finally:page.mouse.up(button=kw.get('button','left'))
                else:page.mouse.click(x,y,button=kw.get('button','left'),
                           click_count=2 if method=='doubleClick' else kw.get('clicks',1))
                self.position=(x,y)
            elif method in ('hotkey','press'):
                keys=kw['keys'];keys=keys if isinstance(keys,list) else [keys]
                mapping={'ctrl':'Control','alt':'Alt','shift':'Shift','win':'Meta','enter':'Enter',
                    'esc':'Escape','space':'Space','backspace':'Backspace','delete':'Delete',
                    'pageup':'PageUp','pagedown':'PageDown','up':'ArrowUp','down':'ArrowDown',
                    'left':'ArrowLeft','right':'ArrowRight','tab':'Tab','home':'Home','end':'End'}
                if method=='hotkey' and [k.lower() for k in keys] in (['ctrl','v'],['command','v']):
                    page.keyboard.insert_text(self.clipboard)
                elif method=='hotkey':page.keyboard.press('+'.join(mapping.get(k.lower(),k) for k in keys))
                else:
                    for _ in range(kw.get('presses',1)):
                        for key in keys:page.keyboard.press(mapping.get(key.lower(),key))
            elif method=='write':page.keyboard.insert_text(kw['message'])
            elif method=='copy':self.clipboard=kw['text']
            elif method=='scroll':
                if 'x' in kw and 'y' in kw:page.mouse.move(kw['x'],kw['y'])
                page.mouse.wheel(0,-kw['clicks']*100)
            elif method=='sleep':time.sleep(kw['seconds'])
            action['raw_prediction']=canonical[0]
        # Official NONE performs no extra browser input; it captures the official
        # observation/info after our literal pixel/keyboard input.
        observation,reward,terminated,truncated,info=self.env.step(action)
        if info.get('fail_error'):raise RuntimeError('official observation failed: '+str(info['fail_error'])[:300])
        self.trajectory.extend([action,{'observation':observation,'info':info}])
        return self._screen(observation),0,terminated or truncated,{}

    def evaluate(self):
        if not self.finished:self.finish({'type':'done'})
        return float(self.evaluator(self.trajectory,str(self.config_file),self.env.page))

    def close(self):self.env.close()
