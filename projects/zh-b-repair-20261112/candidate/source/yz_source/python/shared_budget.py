"""Serialized short accounting transactions, with unchanged cumulative limits."""
import fcntl
import sqlite3
import time
import uuid
import os
import threading
from contextlib import contextmanager
from pathlib import Path

class SharedBudget:
    def __init__(self, config):
        self._db = None
        self._thread_lock = threading.RLock()
        self.path=Path(config['path'])
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.unlimited=config.get('monetary_limits_disabled',False)
        self.bucket=config['bucket']
        self.total_limit=float(config['total_limit_cny'])
        self.bucket_limit=float(config['bucket_limit_cny'])
        if not self.bucket or not 0 < self.bucket_limit <= self.total_limit:
            raise ValueError('Invalid shared budget limits')
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS calls (id TEXT PRIMARY KEY, bucket TEXT, role TEXT, charge REAL, status TEXT, created REAL)')
            db.execute('CREATE TABLE IF NOT EXISTS limits (name TEXT PRIMARY KEY, amount REAL)')
            for name,value in [('total',self.total_limit),('bucket:'+self.bucket,self.bucket_limit)]:
                db.execute('INSERT OR IGNORE INTO limits VALUES (?,?)',(name,value))
                if not self.unlimited and db.execute('SELECT amount FROM limits WHERE name=?',(name,)).fetchone()[0]!=value:
                    raise ValueError('Existing budget limit cannot be silently changed')

    @contextmanager
    def connect(self):
        # FIFO admission prevents a busy caller repeatedly overtaking waiters.
        # Reuse the connection to avoid checkpoint-on-last-close for each call.
        with self._thread_lock:
            queue=self.path.with_suffix(self.path.suffix+'.writer-queue')
            queue.mkdir(exist_ok=True)
            ticket=queue/(str(time.monotonic_ns()).zfill(22)+'-'+uuid.uuid4().hex)
            hidden=ticket.with_name('.'+ticket.name)
            owner=hidden.open('x')
            fcntl.flock(owner,fcntl.LOCK_EX)
            hidden.replace(ticket)
            lock=self.path.with_suffix(self.path.suffix+'.writer.lock').open('a')
            acquired=False;deadline=time.monotonic()+600
            try:
                while not acquired:
                    for entry in sorted(p for p in queue.iterdir() if not p.name.startswith('.')):
                        if entry!=ticket:
                            # Ticket flock survives PID namespaces and is
                            # automatically released if its owner crashes.
                            try:
                                with entry.open('r') as peer:
                                    try:fcntl.flock(peer,fcntl.LOCK_EX|fcntl.LOCK_NB)
                                    except BlockingIOError:break
                                    entry.unlink(missing_ok=True)
                            except FileNotFoundError:pass
                            continue
                        try:
                            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                            acquired=True
                        except BlockingIOError:pass
                        break
                    if not acquired:
                        if time.monotonic()>=deadline:
                            raise TimeoutError('Accounting writer admission exceeded 600 seconds; no model request sent')
                        time.sleep(.025)
                if self._db is None:
                    self._db=sqlite3.connect(self.path,timeout=120,check_same_thread=False)
                    self._db.execute('PRAGMA synchronous=FULL')
                    if self._db.execute('PRAGMA journal_mode').fetchone()[0]!='wal':
                        self._db.execute('PRAGMA journal_mode=WAL')
                db=self._db
                db.execute('BEGIN IMMEDIATE')
                try:
                    yield db
                    db.commit()
                except BaseException:
                    db.rollback()
                    raise
            finally:
                if acquired:fcntl.flock(lock,fcntl.LOCK_UN)
                lock.close()
                ticket.unlink(missing_ok=True)
                owner.close()

    def close(self):
        with self._thread_lock:
            if self._db is not None:
                self._db.close();self._db=None

    def reserve(self,role,amount):
        with self.connect() as db:
            total=db.execute('SELECT COALESCE(SUM(charge),0) FROM calls').fetchone()[0]
            bucket=db.execute('SELECT COALESCE(SUM(charge),0) FROM calls WHERE bucket=?',(self.bucket,)).fetchone()[0]
            if not self.unlimited and (total+amount > self.total_limit+1e-12 or bucket+amount > self.bucket_limit+1e-12):
                raise ValueError('Shared experiment or cumulative task budget cannot reserve next request')
            identity=str(uuid.uuid4())
            db.execute('INSERT INTO calls VALUES (?,?,?,?,?,?)',(identity,self.bucket,role,amount,'reserved',time.time()))
        return identity

    def settle(self,identity,amount):
        with self.connect() as db:
            cursor=db.execute('UPDATE calls SET charge=?,status=? WHERE id=? AND bucket=?',(amount,'settled',identity,self.bucket))
            if cursor.rowcount!=1:raise ValueError('Unknown shared reservation')
