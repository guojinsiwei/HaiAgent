"""Connect to the previously approved IP directly, retaining hostname TLS and no fallback."""
from pathlib import Path
import json,hashlib
def install(root):
    path=root/'model_proxy.py'
    old='try:addresses=socket.getaddrinfo(host,port,family,socket.SOCK_STREAM)'
    new="""try:
            if host!='api-cn.relaycore.cn' or port!=443 or REGIONAL_INGRESS!=frozenset(('86.53.207.207',)):
                raise OSError('unapproved_model_peer')
            addresses=(socket.getaddrinfo('86.53.207.207',443,socket.AF_INET,socket.SOCK_STREAM,0,socket.AI_NUMERICHOST)
                       if family==socket.AF_INET else [])"""
    text=path.read_text()
    assert text.count(old)==1 and not (root/'launch-once.marker').exists()
    path.write_text(text.replace(old,new))
    lock=root/'ready.json'
    data=json.loads(lock.read_bytes())
    data['files']['model_proxy.py']=hashlib.sha256(path.read_bytes()).hexdigest()
    lock.write_text(json.dumps(data,indent=2)+'\n')

