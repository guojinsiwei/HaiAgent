"""Literal pixel/keyboard bridge to the pinned, VM-free Lite.OSWorld API."""
import ast
import asyncio
import io
import math

from .actions import normalize_action


def desktop_actions(code, size, clipboard=''):
    """Project the already validated GUI subset onto CUA's canonical actions."""
    if code == 'WAIT':return [{'action':'wait','duration':.5}], clipboard
    canonical=normalize_action(code)
    if len(canonical)!=1:raise ValueError('one literal action required')
    node=ast.parse(canonical[0]).body[0].value
    method=node.func.attr;args=[ast.literal_eval(a) for a in node.args]
    kw={k.arg:ast.literal_eval(k.value) for k in node.keywords}
    fields={'click':['x','y','clicks','interval','button','duration'],
            'doubleClick':['x','y','interval','button','duration'],
            'moveTo':['x','y','duration'],'dragTo':['x','y','duration','button'],
            'press':['keys','presses','interval'],'write':['message','interval'],
            'scroll':['clicks','x','y'],'sleep':['seconds'],'copy':['text']}
    if method=='hotkey':kw['keys']=args
    else:kw={**dict(zip(fields[method],args)),**kw}
    def coordinate():
        if 'x' not in kw or 'y' not in kw:return None
        return [max(0,min(1000,round(kw['x']*1000/size[0]))),
                max(0,min(1000,round(kw['y']*1000/size[1])))]
    if method in ('click','doubleClick'):
        return [dict(action='click',coordinate=coordinate(),button=kw.get('button','left'),
                     clicks=2 if method=='doubleClick' else kw.get('clicks',1))],clipboard
    if method in ('moveTo','dragTo'):
        return [dict(action='mouse_move' if method=='moveTo' else 'drag',coordinate=coordinate())],clipboard
    if method=='copy':return [{'action':'screenshot'}],kw['text']
    if method=='write':return [{'action':'type','text':kw['message']}],clipboard
    if method=='sleep':return [{'action':'wait','duration':kw['seconds']}],clipboard
    if method=='scroll':
        return [dict(action='scroll',direction='up' if kw['clicks']>0 else 'down',
                     amount=abs(kw['clicks']),coordinate=coordinate())],clipboard
    keys=kw['keys'];keys=keys if isinstance(keys,list) else [keys]
    if method=='hotkey':
        if [k.lower() for k in keys]==['ctrl','v'] and clipboard:
            return [{'action':'type','text':clipboard}],clipboard
        return [{'action':'key','keys':keys}],clipboard
    return [{'action':'key','keys':[k]} for _ in range(kw.get('presses',1)) for k in keys],clipboard


class CUALiteEnvironment:
    live=True

    def __init__(self, task, *, max_steps, environment=None):
        self.loop=asyncio.new_event_loop()
        if environment is None:
            import lite.gym as gym
            environment=gym.make('lite.osworld@'+task['environment_task']['cua_task_id'],
                                 max_steps=max_steps,post_action_delay=.5)
        self.env=environment;self.clipboard='';self.last=None;self.score=None;self.finished=False

    def reset(self, **kwargs):
        from PIL import Image
        observation=self.loop.run_until_complete(self.env.reset())
        if not observation.image:raise RuntimeError('Lite.OSWorld reset returned no screenshot')
        self.last=observation.image;self.size=Image.open(io.BytesIO(self.last)).size
        return {'screenshot':self.last}

    def _step(self, tool, arguments):
        from lite.core.tools.calls import make_tool_call
        result=self.loop.run_until_complete(self.env.step([make_tool_call(tool,arguments)]))
        errors=[x.error for x in result.results if x.error]
        if errors:raise RuntimeError('Lite.OSWorld action receipt: '+'; '.join(errors))
        for item in result.results:
            if item.images:self.last=item.images[-1]
        if result.reward is not None:self.score=float(result.reward)
        self.finished=result.terminated or result.truncated
        return {'screenshot':self.last},0,self.finished,{}

    def step(self, code, pause=.5):
        if code in ('DONE','FAIL'):
            self.finish({'type':code.lower()});return {'screenshot':self.last},0,True,{}
        actions,self.clipboard=desktop_actions(code,self.size,self.clipboard)
        return self._step('computer',{'actions':actions})

    def finish(self, action):
        if self.finished:return
        if action.get('answer'):
            self._step('response',{'text':action['answer']})
        else:self._step('terminate',{'status':'success' if action['type']=='done' else 'failure'})

    def evaluate(self):
        if not self.finished:self.finish({'type':'done'})
        if self.score is None or not math.isfinite(self.score):
            raise RuntimeError('Lite.OSWorld terminal response has no finite official reward')
        return self.score

    def close(self):
        try:self.loop.run_until_complete(self.env.close())
        finally:self.loop.close()
