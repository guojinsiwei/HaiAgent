"""Use a per-trial Docker peer for egress and a private Unix socket for accounting."""
import contextlib
import json
import os
from pathlib import Path
import selectors
import socket
import socketserver
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit
import uuid

ROOT=Path(__file__).resolve().parent
IMAGE='tb2-paired36-frozen.local/task/sqlite-db-truncate:20251031'
SOCKET=ROOT/'.budget.sock'


def relay(left,right):
    with selectors.DefaultSelector() as poll:
        poll.register(left,selectors.EVENT_READ,right)
        poll.register(right,selectors.EVENT_READ,left)
        while True:
            ready=poll.select(timeout=120)
            if not ready:
                return
            for key,_ in ready:
                data=key.fileobj.recv(65536)
                if not data:
                    return
                key.data.sendall(data)


class HostBudgetHandler(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.create_connection(self.server.upstream,timeout=10) as upstream:
            upstream.settimeout(120)
            relay(self.request,upstream)


class ContainerBudgetHandler(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as upstream:
            upstream.settimeout(120)
            upstream.connect('/opt/paired36/budget.sock')
            relay(self.request,upstream)


class UnixBudget(socketserver.ThreadingUnixStreamServer):
    daemon_threads=True


class TCPBudget(socketserver.ThreadingTCPServer):
    daemon_threads=True
    allow_reuse_address=True


@contextlib.contextmanager
def host_budget(url,socket_path=SOCKET):
    parsed=urlsplit(url)
    assert parsed.scheme=='http' and parsed.hostname in ('172.17.0.1','127.0.0.1')
    if socket_path.exists() or socket_path.is_symlink():
        assert socket_path.is_socket() and not socket_path.is_symlink() and socket_path.stat().st_uid==os.getuid()
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as existing:
            try:
                existing.connect(str(socket_path))
            except ConnectionRefusedError:
                socket_path.unlink()
            else:
                raise RuntimeError('Budget socket is still in use')
    with UnixBudget(str(socket_path),HostBudgetHandler) as server:
        socket_path.chmod(0o600)
        server.upstream=parsed.hostname,parsed.port
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            socket_path.unlink(missing_ok=True)
            thread.join(timeout=3)


def docker(*args,timeout=30,check=True):
    return subprocess.run(['docker',*args],capture_output=True,text=True,timeout=timeout,check=check)


def trial_network(environment):
    from harbor.environments.docker.docker import _sanitize_docker_compose_project_name
    owner=_sanitize_docker_compose_project_name(environment.session_id)
    docs=docker('ps','-q','--filter','label=com.docker.compose.project='+owner,
                '--filter','label=com.docker.compose.service=main').stdout.split()
    assert len(docs)==1,'Expected exactly one live Harbor main container'
    main=json.loads(docker('inspect',docs[0]).stdout)[0]
    networks=list(main['NetworkSettings']['Networks'])
    network=next((n for n in networks if n.endswith('_default')),networks[0] if len(networks)==1 else None)
    assert network and len(networks)==1 and network.endswith('_default'),'Expected a single SWE trial network'
    net=json.loads(docker('network','inspect',network).stdout)[0]
    assert net['Internal'] and net['Labels'].get('com.docker.compose.project')==owner
    return network


def mount(source,target):
    return ['--mount',f'type=bind,source={source},destination={target},readonly']


def stop_owned_sidecar(cid, owner):
    try:
        docker('stop','--timeout','2',cid,timeout=90)
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
        # Docker can remove a transient sidecar before the client receives its reply.
        current=docker('inspect',cid,timeout=45,check=False)
        if current.returncode:
            if 'no such' in current.stderr.lower():return
            raise RuntimeError('Cannot establish sidecar cleanup')
        info=json.loads(current.stdout)[0]
        if info['Config']['Labels'].get('paired36.proxy.owner')!=owner:
            raise RuntimeError('Sidecar ownership mismatch')
        if info['State']['Running']:
            docker('stop','--timeout','2',cid,timeout=90)

@contextlib.contextmanager
def sidecar(network,purpose,socket_path=SOCKET):
    assert purpose in ('solver','verifier','probe')
    owner='tb2-paired36-'+uuid.uuid4().hex
    model=purpose!='verifier'
    code='/opt/paired36'
    opts=['--pull=never','-d','--rm','--name',owner,'--label','paired36.proxy.owner='+owner,
          '--network','bridge','--env','SWE_PROXY_PURPOSE='+purpose,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',
          '--user',f'{os.getuid()}:{os.getgid()}', '--memory','160m','--pids-limit','48']
    opts+=mount(ROOT/'dependencies/network_proxy.py',code+'/network_proxy.py')
    opts+=mount(ROOT/'model_proxy.py',code+'/model_proxy.py')
    opts+=mount(Path(__file__).resolve(),code+'/surf3_sidecar.py')
    if model:
        assert socket_path.is_socket()
        opts+=mount(socket_path,code+'/budget.sock')
    def inspected_container():
        inspected=docker('inspect',owner,timeout=30,check=False)
        if inspected.returncode:
            if 'no such' in inspected.stderr.lower():return None
            raise RuntimeError('Sidecar startup cannot be reconciled')
        state=json.loads(inspected.stdout)[0]
        if state['Config']['Labels'].get('paired36.proxy.owner')!=owner:
            raise RuntimeError('Sidecar startup owner mismatch')
        return state

    cid=None
    try:
        try:
            proc=docker('run',*opts,'--entrypoint','python',IMAGE,'-Bu',code+'/surf3_sidecar.py',
                        'serve-model' if model else 'serve-verifier',timeout=180)
            cid=proc.stdout.strip()
        except subprocess.TimeoutExpired:
            # The client can time out after the daemon has created or started it.
            for _ in range(6):
                observed=inspected_container()
                if observed:
                    cid=observed['Id']
                    if observed['State']['Running']:break
                    if observed['State']['Status']!='created':
                        raise RuntimeError('Sidecar exited during startup')
                time.sleep(5)
            else:
                if not cid:raise
                try:docker('start',cid,timeout=180)
                except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
                    observed=inspected_container()
                    if not observed or not observed['State']['Running']:raise
        if not cid:raise RuntimeError('Sidecar container identity missing')
        docker('network','connect',network,cid,timeout=15)
        doc=json.loads(docker('inspect',cid).stdout)[0]
        assert doc['Config']['Labels']['paired36.proxy.owner']==owner
        ip=doc['NetworkSettings']['Networks'][network]['IPAddress']
        assert ip
        for _ in range(150):
            if 'PAIRED36_PROXY_READY' in docker('logs',cid).stdout:
                break
            time.sleep(.2)
        else:
            raise RuntimeError('Trial network proxy did not become ready')
        yield ip
    finally:
        if cid:
            observed=inspected_container()
            if observed and observed['State']['Running']:
                stop_owned_sidecar(cid,owner)


@contextlib.contextmanager
def verifier_network(verifier):
    original=dict(verifier.verifier_env or {})
    with sidecar(trial_network(verifier.environment),'verifier') as ip:
        address=f'http://{ip}:28479'
        verifier.verifier_env=dict(original,HTTP_PROXY=address,HTTPS_PROXY=address,http_proxy=address,
            https_proxy=address,NO_PROXY='localhost,127.0.0.1,::1',no_proxy='localhost,127.0.0.1,::1')
        try:
            yield
        finally:
            verifier.verifier_env=original


def serve(purpose):
    from network_proxy import ThreadingHTTPServer,Handler
    if purpose=='serve-model':
        with (ThreadingHTTPServer(('0.0.0.0',28479),Handler) as proxy,
              TCPBudget(('0.0.0.0',55919),ContainerBudgetHandler) as budget):
            threading.Thread(target=proxy.serve_forever,daemon=True).start()
            print('PAIRED36_PROXY_READY',flush=True)
            budget.serve_forever()
    else:
        with ThreadingHTTPServer(('0.0.0.0',28479),Handler) as proxy:
            print('PAIRED36_PROXY_READY',flush=True)
            proxy.serve_forever()


if __name__=='__main__':
    serve(sys.argv[1])

