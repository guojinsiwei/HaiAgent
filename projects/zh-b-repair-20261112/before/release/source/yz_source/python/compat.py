"""Safe absolute-pixel action adapter around the pinned OpenCUA parser."""
import ast
import math
import operator
import re

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv}

def constant(node, depth=0):
    if depth > 8: raise ValueError('constant expression too deep')
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        a, b = constant(node.left, depth+1), constant(node.right, depth+1)
        if type(a) not in (int, float) or type(b) not in (int, float):
            raise ValueError('arithmetic requires numbers')
        value = OPS[type(node.op)](a, b)
    else:
        value = ast.literal_eval(node)
    if type(value) in (int,float) and (not math.isfinite(value) or abs(value)>100000):
        raise ValueError('constant outside bounds')
    return value

def adapt_response(text, size):
    """Canonicalize declared pixel calls without regex coordinate conversion.

    Fractional legacy pairs in [0,1] are accepted only when at least one is
    nonintegral. Integer (0,1) stays pixels. Never infer units from crop size.
    """
    matches=list(re.finditer(r'^```(?:python|code)?[ \t]*\r?\n(.*?)```[ \t]*(?=\r?$)', text, re.S|re.I|re.M))
    if not matches: raise ValueError('missing fenced GUI action')
    if len(matches)!=1: raise ValueError('ambiguous multiple GUI code blocks; return one action only')
    match=matches[-1]; tree=ast.parse(match.group(1))
    # Accept only the exact no-argument wait dictionary emitted by this API.
    # Mixed batches must retain their preceding key/click operations.
    normalized=[]
    for statement in tree.body:
        if isinstance(statement,ast.Expr) and isinstance(statement.value,ast.Dict):
            value=ast.literal_eval(statement.value)
            if value!={'name':'computer.wait','parameters':{}}:
                raise ValueError('unsupported dictionary action')
            statement=ast.parse('computer.wait()' if len(tree.body)==1 else 'pyautogui.sleep(1)').body[0]
        if isinstance(statement,ast.Expr) and isinstance(statement.value,ast.Call):
            call=statement.value
            if (isinstance(call.func,ast.Attribute) and isinstance(call.func.value,ast.Name)
                    and call.func.value.id=='computer' and call.func.attr=='wait'):
                if call.args or call.keywords:
                    raise ValueError('computer.wait takes no arguments')
                if len(tree.body)>1:
                    # Match OSWorld WAIT semantics while preserving batch order.
                    statement=ast.parse('pyautogui.sleep(1)').body[0]
                    call=statement.value
            if isinstance(call.func,ast.Attribute) and isinstance(call.func.value,ast.Name) and call.func.value.id in {'time','pyautogui'} and call.func.attr=='sleep':
                values=[constant(x) for x in call.args]+[constant(x.value) for x in call.keywords]
                if len(values)!=1 or type(values[0]) not in (int,float) or not 0<=values[0]<=100000:
                    raise ValueError('wait requires a finite nonnegative bounded literal')
                remaining=values[0]
                while remaining>30:
                    normalized.append(ast.parse('pyautogui.sleep(30)').body[0]);remaining-=30
                statement=ast.parse('pyautogui.sleep('+repr(remaining)+')').body[0]
        normalized.append(statement)
    tree.body=normalized
    for node in ast.walk(tree):
        if not isinstance(node,ast.Call): continue
        for i,a in enumerate(node.args): node.args[i]=ast.Constant(constant(a)) if isinstance(a,ast.BinOp) else a
        for k in node.keywords:
            if isinstance(k.value,ast.BinOp): k.value=ast.Constant(constant(k.value))
        if not isinstance(node.func,ast.Attribute) or not isinstance(node.func.value,ast.Name): continue
        module, method=node.func.value.id,node.func.attr
        if module=='computer':
            if len(tree.body)!=1 or method not in {'wait','terminate'}: raise ValueError('invalid control action')
            if method=='terminate':
                values={k.arg:constant(k.value) for k in node.keywords}
                if values.get('status') not in {'success','fail','failure'}: raise ValueError('invalid termination')
                # Vendor searches the whole call for "fail". Canonicalize only
                # the explicit status, so explanatory text cannot reverse it.
                status='fail' if values['status']=='failure' else values['status']
                node.args=[];node.keywords=[ast.keyword(arg='status',value=ast.Constant(status))]
            continue
        if module!='pyautogui' or method not in {'click','doubleClick','tripleClick','rightClick','middleClick','moveTo','dragTo','mouseDown','mouseUp','scroll','hscroll','vscroll'}: continue
        offset=1 if method in {'scroll','hscroll','vscroll'} else 0
        refs={k.arg:k.value for k in node.keywords if k.arg in {'x','y'}}
        for i,key in enumerate(('x','y')):
            if len(node.args)>i+offset: refs[key]=node.args[i+offset]
        if not refs: continue
        if set(refs)!={'x','y'}: raise ValueError('supply both x and y, or neither')
        xy=[constant(refs[key]) for key in ('x','y')]
        if not all(type(v) in (int,float) for v in xy): raise ValueError('invalid coordinates')
        legacy=all(0<=v<=1 for v in xy) and any(v!=int(v) for v in xy)
        pixels=[round(xy[i]*size[i]) if legacy else round(xy[i]) for i in range(2)]
        if not all(0<=pixels[i]<size[i] for i in range(2)): raise ValueError('coordinates outside full screenshot')
        for i,key in enumerate(('x','y')):
            value=pixels[i]
            if len(node.args)>i+offset: node.args[i+offset]=ast.Constant(value)
            for kw in node.keywords:
                if kw.arg==key: kw.value=ast.Constant(value)
    code=ast.unparse(ast.fix_missing_locations(tree))
    control=any(isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and
        isinstance(n.func.value,ast.Name) and n.func.value.id=='computer' for n in ast.walk(tree))
    if not control:
        from .actions import validate_actions
        validate_actions([code])
    # The pinned parser treats inline triple-backtick prose as code delimiters.
    # Preserve that prose while giving it exactly one executable fenced block.
    prefix=text[:match.start()].replace('```','`')
    if not re.search(r'^##\s*Action\s*:',prefix,re.M|re.I):
        prefix+='\n## Action:\nExecute the single validated GUI action below.\n'
    return prefix+'```python\n'+code+'\n```'+text[match.end():].replace('```','`')


def install_absolute_projector(module):
    """Project only coordinate AST nodes, preserving every other argument.

    The vendor's regex reconstruction drops positional scroll amounts when x/y
    keywords are present. Its coordinate formulas are retained; vendor bytes,
    request construction and parsing stay pinned.
    """
    if getattr(module,'_suz_absolute_projector',False):return
    def project(code,screen_width,screen_height,coordinate_type='relative'):
        from .actions import validate_actions
        validate_actions([code])
        if coordinate_type=='absolute':
            return code
        if coordinate_type not in ('relative','qwen25'):
            raise ValueError('Unsupported coordinate type: '+coordinate_type)
        tree=ast.parse(code)
        names={'click','rightClick','middleClick','doubleClick','tripleClick',
               'moveTo','dragTo','mouseDown','mouseUp','scroll','hscroll','vscroll'}
        for call in ast.walk(tree):
            if not (isinstance(call,ast.Call) and isinstance(call.func,ast.Attribute)
                    and isinstance(call.func.value,ast.Name) and call.func.value.id=='pyautogui'
                    and call.func.attr in names):continue
            offset=1 if call.func.attr in ('scroll','hscroll','vscroll') else 0
            refs={}
            for i,name in enumerate(('x','y')):
                if len(call.args)>offset+i:refs[name]=('arg',offset+i,call.args[offset+i])
            for kw in call.keywords:
                if kw.arg in ('x','y'):
                    if kw.arg in refs:raise ValueError('Duplicate coordinate argument: '+kw.arg)
                    refs[kw.arg]=('kw',kw,kw.value)
            if not all(name in refs for name in ('x','y')):continue
            x,y=(float(constant(refs[name][2])) for name in ('x','y'))
            if coordinate_type=='relative':
                xy=(int(round(x*screen_width)),int(round(y*screen_height)))
            else:
                height,width=module.smart_resize(height=screen_height,width=screen_width,
                    factor=28,min_pixels=3136,max_pixels=12845056)
                xy=(int(round(x*width)),int(round(y*height))) if 0<=x<=1 and 0<=y<=1 else (int(x/width*screen_width),int(y/height*screen_height))
            for name,value in zip(('x','y'),xy):
                kind,target,_=refs[name]
                if kind=='arg':call.args[target]=ast.Constant(value)
                else:target.value=ast.Constant(value)
            # Keep the existing canonical wire spelling for supported mouse
            # calls; only consume a contiguous prefix, never erase arguments.
            parameters={
                'click':('x','y','clicks','interval','button','duration','pause'),
                'rightClick':('x','y','duration','tween','pause'),
                'middleClick':('x','y','duration','tween','pause'),
                'doubleClick':('x','y','interval','button','duration','pause'),
                'tripleClick':('x','y','interval','button','duration','pause'),
                'moveTo':('x','y','duration','tween','pause'),
                'dragTo':('x','y','duration','button','mouseDownUp','pause'),
            }.get(call.func.attr,())
            while len(call.args)<len(parameters):
                name=parameters[len(call.args)]
                kw=next((k for k in call.keywords if k.arg==name),None)
                if kw is None:break
                call.args.append(kw.value);call.keywords.remove(kw)
        result=ast.unparse(ast.fix_missing_locations(tree))
        validate_actions([result])
        return result
    module.project_coordinate_to_absolute_scale=project
    module._suz_absolute_projector=True
