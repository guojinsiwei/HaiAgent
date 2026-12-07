"""TLS-verified HTTP/2 with phase deadlines and bounded diagnostics."""
from contextlib import contextmanager
from email.parser import BytesParser
import io, json, os, queue, re, shutil, subprocess, threading, time, urllib.error


def quote(value):
    return '"'+str(value).replace('\\','\\\\').replace('"','\\"').replace('\r','\\r').replace('\n','\\n').replace('\t','\\t')+'"'


class TransportError(OSError):
    def __init__(self, category, phase, code=None, received=0, stderr_codes=()):
        self.detail = dict(category=category, phase=phase, curl_code=code,
                           received_bytes=received, stderr_codes=list(stderr_codes))
        self.acceptance = 'not_sent' if code in {5, 6, 7, 35, 60} else 'unknown'
        super().__init__(json.dumps(self.detail, sort_keys=True))


class CurlResponse:
    def __init__(self, process, event, *, total=7200, first_response=1800, idle=600):
        self.process=process; self.event=event; self.first=True; self.count=0
        self.started=time.monotonic(); self.last_data=self.started
        self.total=total; self.first_response=first_response; self.idle=idle
        self.phase='headers'; self.buffer=b''; self.eof=False
        self.chunks=queue.Queue(maxsize=256); self.closed=threading.Event()
        self.stderr_codes=[]
        self.reader=threading.Thread(target=self._pump,daemon=True)
        self.error_reader=threading.Thread(target=self._drain_errors,daemon=True)
        self.reader.start(); self.error_reader.start()

    def _drain_errors(self):
        # Raw stderr may contain URLs, credentials and proxy details. Persist
        # only curl codes; the phase and counters carry the useful diagnosis.
        pending=b''
        while True:
            data=self.process.stderr.read(1024)
            if not data:break
            pending=(pending+data)[-4096:]
            for code in re.findall(rb'curl: \((\d+)\)',pending):
                value=int(code)
                if value not in self.stderr_codes:self.stderr_codes.append(value)

    def _pump(self):
        try:
            while not self.closed.is_set():
                data=self.process.stdout.read1(65536)
                while not self.closed.is_set():
                    try:self.chunks.put(data,timeout=.1);break
                    except queue.Full:continue
                if not data:break
        except (OSError,ValueError):
            if not self.closed.is_set():
                try:self.chunks.put(b'',timeout=.1)
                except queue.Full:pass

    def _error(self, category, code=None):
        self.error_reader.join(timeout=.05)
        return TransportError(category,self.phase,code,self.count,self.stderr_codes)

    def _chunk(self):
        now=time.monotonic()
        total_end=self.started+self.total
        phase_end=self.started+self.first_response if self.first else self.last_data+self.idle
        end=min(total_end,phase_end)
        try:
            if now>=end:raise queue.Empty
            raw=self.chunks.get(timeout=end-now)
        except queue.Empty:
            category='total_timeout' if total_end<=phase_end else ('first_response_timeout' if self.first else 'stream_idle_timeout')
            raise self._error(category) from None
        if not raw:
            code=self.process.wait(timeout=10)
            self.eof=True
            if code:raise self._error('curl_exit',code)
        else:self.last_data=time.monotonic()
        return raw

    def _line(self):
        while b'\n' not in self.buffer and not self.eof:
            self.buffer+=self._chunk()
            if len(self.buffer)>16_000_000:raise self._error('line_size_limit')
        if b'\n' in self.buffer:
            raw,self.buffer=self.buffer.split(b'\n',1)
            return raw+b'\n'
        raw,self.buffer=self.buffer,b''
        return raw

    def headers_ready(self):
        for _ in range(8):
            status=self._line()
            if not status.startswith(b'HTTP/'):raise self._error('missing_response_headers')
            parts=status.decode('ascii',errors='replace').strip().split(' ',2)
            self.protocol=parts[0];self.status=int(parts[1]);headers=[];size=0
            while True:
                line=self._line()
                if line in (b'\r\n',b'\n'):break
                if not line:raise self._error('incomplete_response_headers')
                size+=len(line)
                if size>65536:raise self._error('header_size_limit')
                headers.append(line)
            self.headers=BytesParser().parsebytes(b''.join(headers))
            if self.status>=200:break
        else:raise self._error('too_many_interim_headers')
        self.phase='first_body'
        if self.event:self.event('response_headers',f'{self.protocol}:{self.status}')
        return self

    def __iter__(self):
        while True:
            raw=self._line()
            if not raw:break
            if self.first:
                self.first=False;self.phase='stream'
                if self.event:self.event('first_body_line')
            self.count+=len(raw)
            yield raw

    def read(self):
        data=bytearray()
        for raw in self:
            data.extend(raw)
            if len(data)>16_000_000:raise self._error('body_size_limit')
        return bytes(data)

    def close(self):
        self.closed.set()
        if self.process.poll() is None:
            self.process.terminate()
            try:self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:self.process.kill();self.process.wait(timeout=3)
        self.reader.join(timeout=3);self.error_reader.join(timeout=3)


@contextmanager
def open_completion(url,payload,headers,timeout,event=None,*,connect_timeout=120,first_response_timeout=1800,idle_timeout=600):
    binary=shutil.which('curl')
    if not binary:raise TransportError('curl_unavailable','local_setup',7)
    config=['silent','show-error','http2','no-buffer','include','suppress-connect-headers',
            'connect-timeout = '+str(connect_timeout),'max-time = '+str(timeout),
            'retry = 0','url = '+quote(url),'request = "POST"',
            'header = "Accept: text/event-stream"','header = "Cache-Control: no-cache"',
            'header = "Accept-Encoding: identity"','header = "Expect:"']
    config+=['header = '+quote(k+': '+v) for k,v in headers.items()]
    body_fd=os.memfd_create('suz-http-body',flags=os.MFD_CLOEXEC)
    try:
        body=memoryview(json.dumps(payload,ensure_ascii=False).encode())
        while body:
            written=os.write(body_fd,body)
            if not written:raise OSError('Could not prepare request body')
            body=body[written:]
        os.lseek(body_fd,0,os.SEEK_SET)
        config+=['data-binary = '+quote('@/proc/self/fd/'+str(body_fd))]
        process=subprocess.Popen([binary,'--config','-'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,pass_fds=(body_fd,))
    finally:os.close(body_fd)
    response=CurlResponse(process,event,total=timeout,first_response=first_response_timeout,idle=idle_timeout)
    try:
        process.stdin.write(('\n'.join(config)+'\n').encode());process.stdin.close()
        response.headers_ready()
        if response.status>=300:
            body=response.read()
            raise urllib.error.HTTPError(url,response.status,'HTTP response',response.headers,io.BytesIO(body))
        yield response
    finally:
        response.close()
        if not process.stdin.closed:
            try:process.stdin.close()
            except OSError:pass
        for stream in [process.stdout,process.stderr]:stream.close()
