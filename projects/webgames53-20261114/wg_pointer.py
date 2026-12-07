import time
def install(mod):
    prior=mod.validate
    def pointer(kind,x=None,y=None,button='left',duration=0):
        if button not in ('left','right','middle') or (x is None)!=(y is None):raise mod.InvalidAction('Invalid pointer')
        if x is not None and not(type(x) is int and type(y) is int and 0<=x<1280 and 0<=y<720):raise mod.InvalidAction('Invalid coordinates')
        if type(duration) not in (int,float) or not 0<=duration<=10:raise mod.InvalidAction('Invalid duration')
        if kind in ('dragTo','rightClick') and x is None:raise mod.InvalidAction('Missing target')
        return dict(type=kind,x=x,y=y,button=button,duration=duration)
    for name in ('mouseDown','mouseUp','rightClick'):
        def make(kind):
            def single(x=None,y=None,button='left'):return pointer(kind,x,y,'right' if kind=='rightClick' else button)
            return single
        mod._CALLS[('pyautogui',name)]=make(name)
    mod._CALLS[('pyautogui','dragTo')]=lambda x,y,duration=0,button='left':pointer('dragTo',x,y,button,duration)
    orig=mod._CALLS[('pyautogui','click')]
    def click(x,y,clicks=1,interval=0,button='left'):
        if button=='right' and type(clicks) is int and clicks==1 and interval==0:return pointer('rightClick',x,y,'right')
        return orig(x,y,clicks,interval,button)
    mod._CALLS[('pyautogui','click')]=click
    original_scroll = mod._CALLS[('pyautogui', 'scroll')]
    def scroll(clicks, x=None, y=None):
        if x is None and y is None:
            return original_scroll(clicks)
        if type(clicks) is not int or clicks == 0 or abs(clicks) > 100:
            raise mod.InvalidAction('Expected a nonzero literal scroll count within 100')
        if type(x) is not int or type(y) is not int or not (0 <= x < 1280 and 0 <= y < 720):
            raise mod.InvalidAction('Expected a point inside the viewport')
        return dict(type='scrollAt', x=x, y=y, clicks=clicks)
    mod._CALLS[('pyautogui', 'scroll')] = scroll
    def validated(a):
        if a.get('type') == 'scrollAt':
            scroll(a['clicks'], a['x'], a['y'])
            return
        if a.get('type') in ('mouseDown','mouseUp','rightClick','dragTo'):
            pointer(a['type'],a['x'],a['y'],a['button'],a['duration']);return
        return prior(a)
    mod.validate=validated
def execute(page,a):
    if a['type'] == 'scrollAt':
        page.mouse.move(a['x'], a['y'])
        page.mouse.wheel(0, -120 * a['clicks'])
        return
    kind=a['type'];button=a['button'];x=a['x'];y=a['y']
    if kind=='dragTo':
        start=page.evaluate('window.__wgPointerXY || [0,0]');page.mouse.down(button=button)
        try:
            steps=max(1,int(a['duration']*20))
            for i in range(1,steps+1):
                page.mouse.move(start[0]+(x-start[0])*i/steps,start[1]+(y-start[1])*i/steps)
                if a['duration']:page.wait_for_timeout(1000*a['duration']/steps)
        finally:page.mouse.up(button=button)
    else:
        if x is not None:page.mouse.move(x,y)
        if kind=='rightClick':page.mouse.click(x,y,button='right')
        elif kind=='mouseDown':page.mouse.down(button=button)
        elif kind=='mouseUp':page.mouse.up(button=button)
        else:raise ValueError(kind)
