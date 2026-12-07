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

    def initialize(self, obligations):
        self.idle = 0
        self.last_observation = None
        self.items = {f'g{i}':dict(id=f'g{i}', item=text, status='pending', evidence='', frame=None)
                      for i,text in enumerate(obligations)}

    def update(self, points, frame, png, archive, observation=None):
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
