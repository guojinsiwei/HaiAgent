"""Wait for the owned VM's asynchronous screendump to become a valid PNG."""
import io,threading,time,uuid
from PIL import Image
_lock=threading.Lock()
def capture_frame(container,timeout=120,poll_interval=.25):
    path='/dev/shm/suz-frame-'+uuid.uuid4().hex+'.png'
    with _lock:
        try:
            result=container.exec_run(['/bin/sh','-c',"echo 'screendump "+path+" -f png' | nc -w 3 127.0.0.1 7100"])
            if result.exit_code:raise RuntimeError('QEMU frame command failed')
            deadline=time.monotonic()+timeout;last_error='frame file not ready'
            while True:
                read=container.exec_run(['/bin/cat',path],demux=True)
                value,stderr=read.output
                if not read.exit_code and value:
                    if len(value)>16*1024*1024:raise RuntimeError('Unexpected VM frame size')
                    try:
                        with Image.open(io.BytesIO(value)) as image:image.verify()
                        return value
                    except (OSError,ValueError,SyntaxError) as exc:last_error=type(exc).__name__
                if time.monotonic()>=deadline:raise RuntimeError('VM frame did not become readable within '+str(timeout)+' seconds: '+last_error)
                time.sleep(min(poll_interval,max(0,deadline-time.monotonic())))
        finally:container.exec_run(['/bin/rm','-f',path])
