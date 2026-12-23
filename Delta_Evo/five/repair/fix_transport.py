"""AppWorld-only recovery overlay on the locked five-suite transport.

Never resend an unmetered POST. A failed response can back off other independent
requests, never release tool output, reset a lease or become a synthetic success.
"""
from contextlib import contextmanager
from pathlib import Path
import json
import os
import threading
import time

SHARED = Path('/mnt/data3/surf3/delta-five-20261217/core/logs/aw-backoff')


def replace_once(path, old, new):
    text = path.read_text(encoding='utf-8')
    if text.count(old) != 1:
        raise ValueError('transport overlay mismatch: ' + path.name)
    path.write_bytes(text.replace(old, new).encode())


def adapt(tmp):
    """Apply after the R11 stream normalization, in a fresh private copy."""
    stream = tmp/'infra/pair-stream.mjs'
    guard = tmp/'infra/pair-responses.mjs'
    # Add upstream_error to the *metered* pre-output path. The original checks
    # still require known usage, stable IDs, local-only tools and verified ACK.
    replace_once(stream, "const transient=['server_error','upstream_timeout',",
                 "const transient=['server_error','upstream_error','upstream_timeout',")
    replace_once(guard, 'const reason = policyError(error?.code)||policyError(error?.type)',
                 r"""const explicitPolicy=policyError(error?.code)||policyError(error?.type)||
        (error?.code==='invalid_prompt' &&
         /content (?:safety )?policy|content filter|内容安全策略/i.test(String(error?.message??'')));
      let reason = explicitPolicy""")
    replace_once(guard, 'const diagnostic = { error_code:scrub(error?.code),',
                 """const cause=explicitPolicy?'policy_refusal':
        status===502?'gateway_502':
        ['server_error','upstream_error','upstream_timeout','overloaded','service_unavailable'].includes(error?.code)
          ? error.code : null;
      if(cause && reason==='gpt_failed_missing_usage')reason='gpt_'+cause+'_missing_usage';
      const diagnostic = { provider_cause:cause, error_code:scrub(error?.code),""")
    replace_once(guard, "if(reason==='gpt_response_id_changed' && result?.bindingFailure==='extra_item'){",
                 """if(reason==='gpt_failed_transient_metered' ||
             reason==='gpt_response_id_changed' && result?.bindingFailure==='extra_item'){""")


class AppAdmission:
    """Coordinate backoff across controllers before acquiring their API slot."""
    def __init__(self, base, gate, directory):
        self.base = base
        self.directory = Path(directory)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.directory.resolve() != self.directory:
            raise ValueError('invalid shared backoff directory')
        self.gate = gate
        self.waits = {}
        self.lock = threading.Lock()

    @contextmanager
    def state(self):
        import fcntl
        path = self.directory/'state.json'
        with (self.directory/'state.lock').open('a') as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            data = json.loads(path.read_bytes()) if path.exists() else {}
            yield data
            tmp = self.directory/'state.tmp'
            tmp.write_text(json.dumps(data, sort_keys=True))
            os.replace(tmp, path)

    def wait(self, folder, lease):
        started = time.monotonic()
        while True:
            if time.monotonic()-started > 125:
                raise RuntimeError('appworld_health_check_timeout')
            now = time.time()
            with self.state() as s:
                delay = s.get('until', 0) - now
                if delay <= 0:
                    if s.get('ready'):
                        return
                    # Exactly one controller probes. Waiters cannot monopolize
                    # a shared paid slot. Abandoned probes expire automatically.
                    delay = s.get('probe_until', 0) - now
                    if delay <= 0:
                        s['probe_until'] = now + 65
                        s['owner'] = lease
            if delay > 0:
                time.sleep(min(delay, 1))
                continue
            tls, status = None, None
            try:
                # Pinned TLS HEAD. No auth, no model POST and no redirects.
                tls, status = self.gate._ingress_probe()
            except OSError:
                pass
            ok = tls in ('TLSv1.2', 'TLSv1.3') and 200 <= status < 500 and status not in (408,429)
            with self.state() as s:
                if s.get('owner') != lease:
                    continue
                s.update(ready=ok, probe_until=0, owner=None, until=0 if ok else time.time()+10)
            with (folder/'app-health.jsonl').open('a') as f:
                print(json.dumps(dict(lease=lease,time=time.time(),tls=tls,peer=self.gate.PEER,
                                      method='HEAD',status=status,ready=ok)),file=f)
            if ok:
                return

    def observe(self, folder, lease, offset):
        log = folder/'host-ledger.jsonl'
        if not log.exists():
            return
        with log.open('rb') as f:
            f.seek(offset)
            rows = [r for r in map(json.loads, f) if r.get('lease') == lease]
        status = next((r.get('status') for r in rows if r['event']=='headers'),None)
        result = next((r.get('kind') for r in rows if r['event']=='terminal'),None)
        if result == 'response.completed':
            with self.state() as s:
                if s.get('ready'):
                    s['consecutive']=0
            return
        if result!='response.failed' and status not in (408,429,500,502,503,504):
            return
        with self.state() as s:
            n=min(4,s.get('consecutive',0)+1)
            delay=5 * 2**(n-1)
            s.update(ready=False,consecutive=n,until=time.time()+delay,owner=None,probe_until=0)
        with (folder/'app-health.jsonl').open('a') as f:
            print(json.dumps(dict(lease=lease,time=time.time(),status=status,kind=result,
                                  backoff_s=delay,repost=False)),file=f)

    def excluded(self, folder):
        with self.lock:
            total, begin = self.waits.get(folder,(0,None))
            if begin is not None:
                total += time.monotonic()-begin
        return total+self.base.excluded(folder)

    @contextmanager
    def slot(self, folder, lease):
        job = folder.parent/'job.json'
        if not job.exists() or json.loads(job.read_bytes()).get('benchmark')!='appworld':
            with self.base.slot(folder,lease):
                yield
            return
        with self.lock:
            previous = self.waits.get(folder,(0,None))[0]
            begin = time.monotonic()
            self.waits[folder]=(previous,begin)
        try:
            self.wait(folder,lease)
        finally:
            duration=time.monotonic()-begin
            with self.lock:
                self.waits[folder]=(previous+duration,None)
            with (folder/'app-health.jsonl').open('a') as f:
                print(json.dumps(dict(time=time.time(),lease=lease,excluded_s=duration)),file=f)
        with self.base.slot(folder,lease):
            log=folder/'host-ledger.jsonl'
            offset=log.stat().st_size if log.exists() else 0
            try:
                yield
            finally:
                self.observe(folder, lease, offset)


def install(gate, directory=SHARED):
    if isinstance(gate.SLOTS,AppAdmission) or not all(hasattr(gate.SLOTS,k) for k in ('slot','excluded')):
        raise ValueError('unexpected admission controller')
    gate.SLOTS=AppAdmission(gate.SLOTS,gate,directory)
