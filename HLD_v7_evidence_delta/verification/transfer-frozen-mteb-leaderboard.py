"""Transfer one public, frozen image over the internal server-to-server link."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

BASE='tb2-delta-recuris-paired36-relaycore-20261206'
SOURCE=Path('/mnt/sdb/home/lizh639')/BASE/'surf3-migration/extra-images'
TARGET=Path('/mnt/data3/surf3')/(BASE+'-surf3')
ADDRESSES=('172.16.108.236','172.16.108.228')
TASK='mteb-leaderboard'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def serve():
    archive=SOURCE/'mteb-leaderboard.tar'
    with socket.socket() as server:
        server.bind((ADDRESSES[0],0))
        server.listen(2)
        server.settimeout(180)
        print(server.getsockname()[1],flush=True)
        while True:
            client,peer=server.accept()
            if peer[0]==ADDRESSES[1]:
                break
            client.close()
        with client:
            client.settimeout(180)
            deadline=time.monotonic()+1800
            while time.monotonic()<deadline:
                try:
                    command=(Path('/proc/880454')/'cmdline').read_bytes()
                except FileNotFoundError:
                    break
                if b'\0skopeo\0' not in command and b'mteb-leaderboard.tar' not in command:
                    break
                time.sleep(5)
            else:
                raise TimeoutError('Frozen archive is still preparing')
            subprocess.run(['skopeo','inspect','--raw','docker-archive:'+str(archive)],
                           check=True,stdout=subprocess.DEVNULL,timeout=90)
            descriptor=dict(bytes=archive.stat().st_size,sha256=sha(archive))
            client.sendall((json.dumps(descriptor)+'\n').encode())
            with archive.open('rb') as f:
                assert client.sendfile(f)==descriptor['bytes']


def receive(port):
    proof=TARGET/'image-admissions'/f'{TASK}.json'
    if proof.exists():
        return
    folder=TARGET/'incoming'
    archive=folder/'mteb-leaderboard-direct-transfer.tar'
    with socket.create_connection((ADDRESSES[0],port),timeout=10) as conn:
        conn.settimeout(1860)
        with conn.makefile('rb') as inp:
            descriptor=json.loads(inp.readline(1024))
            assert 1_000_000_000 < descriptor['bytes'] < 80*2**30
            conn.settimeout(120)
            progress=0
            digest=hashlib.sha256()
            with archive.open('xb') as out:
                while progress<descriptor['bytes']:
                    block=inp.read(min(8*2**20,descriptor['bytes']-progress))
                    if not block:
                        raise EOFError('Image transfer stopped before the declared length')
                    out.write(block)
                    digest.update(block)
                    progress+=len(block)
            assert digest.hexdigest()==descriptor['sha256']
    if not proof.exists():
        subprocess.run(['docker','load','-i',str(archive)],check=True,timeout=600)
        spec=importlib.util.spec_from_file_location('migration_images',TARGET/'migrate-paired36-surf3.py')
        m=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        assert m.warm_one(TARGET,TASK,'alexgshaw/'+TASK+':20251031',False,False)
    print(proof.read_text(),flush=True)


if __name__=='__main__':
    if sys.argv[1]=='serve':
        serve()
    else:
        receive(int(sys.argv[1]))
