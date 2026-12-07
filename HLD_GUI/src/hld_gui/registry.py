"""Immutable bundle versions with explicit, compare-and-swap publication."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

from .learning import LearningResult
from .schema import Bundle, canonical


def _encode(value):
    return canonical(value).encode('utf-8')


class Registry:
    def __init__(self, root):
        self.root = Path(root)

    @contextmanager
    def _lock(self):
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root/'publication.lock'
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise RuntimeError("Publication lock exists; inspect its owner before recovery") from None
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump(dict(pid=os.getpid()), stream)
            yield
        finally:
            path.unlink()

    def _immutable(self, relative, value):
        path = self.root/relative
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = _encode(value)
        if path.exists():
            if path.read_bytes() != payload:
                raise ValueError("Immutable registry record differs: " + str(relative))
        else:
            with path.open('xb') as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())

    def _activate(self, bundle, previous, receipt):
        event = dict(previous=previous, active=bundle.identity, receipt=receipt)
        event_id = uuid4().hex
        self._immutable('history/'+event_id+'.json', event)
        temp = self.root/('active.'+event_id+'.tmp')
        with temp.open('xb') as stream:
            stream.write(_encode(event))
            stream.flush()
            os.fsync(stream.fileno())
        temp.replace(self.root/'active.json')

    def initialize(self, bundle: Bundle) -> Bundle:
        with self._lock():
            if (self.root/'active.json').exists():
                raise RuntimeError("Registry already initialized")
            self._immutable('versions/'+bundle.identity+'.json', bundle.to_dict())
            self._activate(bundle, None, None)
            committed = self.pin()
        return committed

    def pin(self) -> Bundle:
        """Read once per episode; already-pinned bundles never follow publication."""
        pointer = json.loads((self.root/'active.json').read_text(encoding='utf-8'))
        identity = pointer['active']
        if type(identity) is not str or len(identity) != 64 or any(c not in '0123456789abcdef' for c in identity):
            raise ValueError("Malformed active bundle identity")
        bundle = Bundle.from_dict(json.loads((self.root/'versions'/(identity+'.json')).read_text(encoding='utf-8')))
        if bundle.identity != identity:
            raise ValueError("Stored bundle hash differs")
        return bundle

    def publish(self, result: LearningResult, *, expected_parent: str) -> Bundle:
        if not isinstance(result, LearningResult) or not result.approved:
            raise ValueError("Both development and confirmation must approve before publication")
        if result.parent_id != expected_parent or result.candidate.identity == expected_parent:
            raise ValueError("Approval is not bound to the expected parent and changed candidate")
        with self._lock():
            if self.pin().identity != expected_parent:
                raise RuntimeError("Stale parent; candidate needs fresh validation")
            record = result.to_dict()
            receipt_id = hashlib.sha256(_encode(record)).hexdigest()
            self._immutable('receipts/'+receipt_id+'.json', record)
            self._immutable('versions/'+result.candidate.identity+'.json', result.candidate.to_dict())
            self._activate(result.candidate, expected_parent, receipt_id)
            committed = self.pin()
        return committed
