"""TLS-verified HTTP/2 SSE transport. Secrets are piped, never put in argv."""
from contextlib import contextmanager
from email.parser import BytesParser
import io,json,os,shutil,subprocess,urllib.error

def quote(value):
    return '"'+str(value).replace('\\','\\\\').replace('"','\\"').replace('\r','\\r').replace('\n','\\n').replace('\t','\\t')+'"'

class CurlResponse:
    def __init__(self,process,event):
        self.process=process;self.event=event;self.first=True;self.count=0
        for _ in range(5):
            status=process.stdout.readline()
            if not status.startswith(b'HTTP/'):
                raise OSError('HTTP/2 transport closed before response headers')
            parts=status.decode('ascii',errors='replace').strip().split(' ',2)
            self.protocol=parts[0];self.status=int(parts[1]);headers=[]
            while True:
                line=process.stdout.readline()
                if line in [b'\r\n',b'\n']:break
                if not line:raise OSError('Incomplete response headers')
                headers.append(line)
            self.headers=BytesParser().parsebytes(b''.join(headers))
            if self.status>=200:break
        if self.event:self.event('response_headers',f'{self.protocol}:{self.status}')
    def __iter__(self):
        while True:
            raw=self.process.stdout.readline()
            if not raw:break
            if self.first:
                self.first=False
                if self.event:self.event('first_body_line')
            self.count+=len(raw);yield raw
        code=self.process.wait(timeout=5)
        if code:
            if self.event:self.event('curl_exit',str(code))
            raise OSError('HTTP/2 transport process failed: '+str(code))
    def read(self):
        data=self.process.stdout.read();code=self.process.wait(timeout=5)
        if code:
            if self.event:self.event('curl_exit',str(code))
            raise OSError('HTTP/2 transport process failed: '+str(code))
        return data

@contextmanager
def open_completion(url,payload,headers,timeout,event=None):
    binary=shutil.which('curl')
    if not binary:raise OSError('Validated HTTP/2 transport unavailable')
    # No automatic POST retry, redirect following, total experiment timeout,
    # proxy bypass, relaxed TLS, or alternate billing endpoint is introduced.
    config=['silent','show-error','http2','no-buffer','include',
            'connect-timeout = 20','speed-limit = 1','speed-time = '+str(max(1,int(timeout))),
            'retry = 0','url = '+quote(url),'request = "POST"',
            'header = "Accept: text/event-stream"','header = "Cache-Control: no-cache"',
            'header = "Accept-Encoding: identity"','header = "Expect:"']
    config+=['header = '+quote(k+': '+v) for k,v in headers.items()]
    # curl 7.88 rejects long config lines (ordinary screenshots exceed its bound).
    # Keep the request body in an anonymous in-memory fd, not the config parser.
    # Credentials still enter only through the short stdin config; no disk files.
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
    finally:
        os.close(body_fd)
    try:
        process.stdin.write(('\n'.join(config)+'\n').encode());process.stdin.close()
        response=CurlResponse(process,event)
        if response.status>=300:
            body=response.read()
            raise urllib.error.HTTPError(url,response.status,'HTTP response',response.headers,io.BytesIO(body))
        yield response
    finally:
        if process.poll() is None:
            process.terminate()
            try:process.wait(timeout=3)
            except subprocess.TimeoutExpired:process.kill();process.wait()
        if not process.stdin.closed:
            try:process.stdin.close()
            except OSError:pass
        for stream in [process.stdout,process.stderr]:stream.close()
