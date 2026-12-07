"""Stable task obligations and bounded milestone evidence, owned by the runtime."""
from collections import OrderedDict, deque
from copy import deepcopy


class Evidence:
    def __init__(self, recent, milestones):
        self.recent = deque(maxlen=recent)
        self.milestones = OrderedDict()
        self.limit = milestones

    def append(self, pair):
        self.recent.append(pair)

    def pin(self, goal_id, pair):
        self.milestones[goal_id] = pair
        self.milestones.move_to_end(goal_id)
        while len(self.milestones) > self.limit:
            self.milestones.popitem(last=False)

    def discard(self, goal_id):
        self.milestones.pop(goal_id, None)

    def __iter__(self):
        return iter(dict(list(self.recent) + list(self.milestones.values())).items())


class Goals:
    def __init__(self):
        self.items = {}
        self.idle = 0
        self.last_observation = None
        self.roots = {}
        self.retired = {}
        self.next_id = 0

    def initialize(self, obligations):
        self.idle = 0
        self.last_observation = None
        self.items = {f'g{i}':dict(id=f'g{i}', item=text, status='pending', evidence='', frame=None)
                      for i,text in enumerate(obligations)}
        self.roots = {k:v['item'] for k,v in self.items.items()}
        self.retired = {}
        self.next_id = len(self.items)
        for v in self.items.values():v.update(parent=None,children=[],requires=[])

    @staticmethod
    def _check_graph(items):
        visited,active=set(),set()
        def visit(key):
            if key in active:raise ValueError('goal dependency cycle')
            if key in visited:return
            active.add(key)
            for child in items[key]['children']+items[key]['requires']:
                if child not in items:raise ValueError('unknown goal dependency')
                visit(child)
            active.remove(key);visited.add(key)
        for key in items:visit(key)

    def revise(self, operations, archive):
        """Atomic goal patch. Original obligations survive every valid revision."""
        if not isinstance(operations,list) or len(operations)>8:raise ValueError('at most 8 goal operations')
        items,retired=deepcopy(self.items),deepcopy(self.retired)
        number=self.next_id;invalidated=set()
        def text(value):
            if not isinstance(value,str) or not value.strip() or len(value)>1000:raise ValueError('bounded nonempty goal text required')
            return value
        def allocate(label,parent):
            nonlocal number
            key=f'g{number}';number+=1
            items[key]=dict(id=key,item=text(label),status='pending',evidence='',frame=None,
                            parent=parent,children=[],requires=[])
            return key
        for op in operations:
            if not isinstance(op,dict) or not isinstance(op.get('op'),str):raise ValueError('goal operation must be an object')
            if op['op']=='split':
                if set(op)!={'op','target','items'} or not isinstance(op['target'],str) or op['target'] not in items:raise ValueError('invalid split target')
                parent=items[op['target']]
                if parent['children'] or not isinstance(op['items'],list) or not 2<=len(op['items'])<=6:raise ValueError('split a leaf into 2..6 steps')
                for label in op['items']:text(label)
                parent['children']=[allocate(label,parent['id']) for label in op['items']]
                invalidated.add(parent['id'])
            elif op['op']=='merge':
                if set(op)!={'op','targets','item'} or not isinstance(op['targets'],list) or not 2<=len(op['targets'])<=6:raise ValueError('merge needs 2..6 sibling leaves')
                ids=op['targets']
                if any(not isinstance(k,str) or k not in items or k in self.roots or items[k]['children'] for k in ids) or len(set(ids))!=len(ids):raise ValueError('cannot merge root obligations or nonleaves')
                parents={items[k]['parent'] for k in ids}
                if len(parents)!=1 or None in parents:raise ValueError('merge only siblings')
                parent=next(iter(parents));key=allocate(op['item'],parent)
                items[key]['requires']=sorted({d for k in ids for d in items[k]['requires']} - set(ids))
                for node in items.values():
                    if set(node['requires']) & set(ids):
                        node['requires']=sorted((set(node['requires'])-set(ids))|{key});invalidated.add(node['id'])
                items[parent]['children']=[k for k in items[parent]['children'] if k not in ids]+[key]
                for k in ids:retired[k]=items.pop(k);invalidated.add(k)
                invalidated.add(parent)
            elif op['op']=='dependencies':
                if set(op)!={'op','target','requires'} or not isinstance(op['target'],str) or op['target'] not in items:raise ValueError('invalid dependency target')
                deps=op['requires']
                if not isinstance(deps,list) or any(not isinstance(k,str) or k not in items for k in deps) or len(set(deps))!=len(deps):raise ValueError('dependencies must be existing distinct IDs')
                if deps!=items[op['target']]['requires']:
                    items[op['target']]['requires']=deps;invalidated.add(op['target'])
            else:raise ValueError('unsupported goal operation')
        if len(items)>64 or number>256:raise ValueError('goal revision capacity exceeded')
        self._check_graph(items)
        if any(k not in items or items[k]['item']!=label or items[k]['parent'] is not None for k,label in self.roots.items()):
            raise ValueError('original obligations are immutable')
        for _ in items:
            invalidated|={k for k,v in items.items() if set(v['children']+v['requires']) & invalidated}
        for k in invalidated:
            if k in items:items[k].update(status='pending',evidence='',frame=None)
        changed=items!=self.items
        self.items,self.retired,self.next_id=items,retired,number
        for k in invalidated:archive.discard(k)
        return dict(changed=changed,invalidated=sorted(invalidated),goals=self.payload())

    def update(self, points, frame, png, archive, observation=None):
        self.validate(dict(progress=False,replan=False,evidence='state update',checkpoints=points))
        changed = False
        progressed = False
        for p in points:
            old = self.items[p['id']]
            transition = old['status'] != p['status']
            changed |= transition
            progressed |= transition and p['status'] == 'done'
            retained = p['id'] in archive.milestones
            if not (p['status'] == 'done' and not transition and retained):
                old.update(status=p['status'], evidence=p['evidence'], frame=frame)
            if p['status'] == 'done' and (transition or not retained):
                archive.pin(p['id'], (frame, png))
            elif p['status'] != 'done':
                archive.discard(p['id'])
        if progressed:
            self.idle = 0
        elif observation is None or observation != self.last_observation:
            self.idle += 1
        self.last_observation = observation
        # A contradicted prerequisite invalidates dependent completion evidence.
        for _ in self.items:
            for k,v in self.items.items():
                if v['status']=='done' and any(self.items[d]['status']!='done' for d in v['children']+v['requires']):
                    v.update(status='pending',evidence='prerequisite invalidated',frame=None)
                    archive.discard(k);changed=True
        return changed

    def payload(self):
        return deepcopy(list(self.items.values()))

    def validate(self, value):
        if not isinstance(value,dict) or set(value) != {'progress','replan','evidence','checkpoints'}:
            raise ValueError('Monitor requires progress/replan/evidence/checkpoints')
        if any(type(value[k]) is not bool for k in ('progress','replan')) or not isinstance(value['evidence'],str) or not value['evidence'].strip():
            raise ValueError('invalid Monitor verdict')
        seen=set()
        if not isinstance(value['checkpoints'],list):
            raise ValueError('checkpoints must be a list')
        for p in value['checkpoints']:
            if not isinstance(p,dict) or set(p) != {'id','status','evidence'}:
                raise ValueError('update existing goal using id/status/evidence')
            if not isinstance(p['id'],str) or not isinstance(p['status'],str) or p['id'] not in self.items or p['id'] in seen or p['status'] not in {'pending','done','blocked'}:
                raise ValueError('unknown/duplicate goal ID or status')
            if not isinstance(p['evidence'],str) or not p['evidence'].strip():
                raise ValueError('visible evidence required')
            seen.add(p['id'])
        proposed={k:v['status'] for k,v in self.items.items()}
        proposed.update({p['id']:p['status'] for p in value['checkpoints']})
        for p in value['checkpoints']:
            node=self.items[p['id']]
            if p['status']=='done' and any(proposed[k]!='done' for k in node['children']+node['requires']):
                raise ValueError('goal completion requires completed children and prerequisites')
