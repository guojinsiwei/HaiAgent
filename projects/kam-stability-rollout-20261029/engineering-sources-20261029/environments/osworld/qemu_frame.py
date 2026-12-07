"""Read the owned VM display without the guest's blocked screenshot endpoint."""
import io,threading,uuid
from PIL import Image
_lock=threading.Lock()
def capture_frame(container):
    path='/dev/shm/suz-frame-'+uuid.uuid4().hex+'.png'
    with _lock:
        result=container.exec_run(['/bin/sh','-c',"echo 'screendump "+path+" -f png' | nc -w 3 127.0.0.1 7100"])
        if result.exit_code:raise RuntimeError('QEMU frame command failed')
        try:
            # Docker archive reads do not reliably include special tmpfs mounts.
            # Read the same bytes through exec, keeping screenshot writes in RAM.
            read=container.exec_run(['/bin/cat',path],demux=True)
            value,stderr=read.output
            if read.exit_code or not value:raise RuntimeError('VM frame read failed')
            if len(value)>16*1024*1024:raise RuntimeError('Unexpected VM frame size')
            with Image.open(io.BytesIO(value)) as image:
                image.verify()
            return value
        finally:container.exec_run(['/bin/rm','-f',path])
