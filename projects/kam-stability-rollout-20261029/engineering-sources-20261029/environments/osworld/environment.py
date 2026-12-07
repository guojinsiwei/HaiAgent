"""CPU-only OSWorld VM wrapper; official setup and evaluators remain unchanged."""
from pathlib import Path
import os
import sys

ROOT=Path(__file__).resolve().parent
os.environ['CUDA_VISIBLE_DEVICES']=''
os.environ['NVIDIA_VISIBLE_DEVICES']='void'
os.environ['OSWORLD_RECORDING_UPDATE']='off'
sys.path.insert(0,str(ROOT/'OSWorld'))


def make_environment(cache_dir):
    # Upstream official local grading fixtures are relative to the OSWorld checkout.
    os.chdir(ROOT/"OSWorld")
    from filelock import FileLock
    import desktop_env.providers.docker.provider as provider_module
    from desktop_env.providers.docker.provider import DockerProvider
    # Other users may also allocate ports. Keep the shared upstream lock; wait
    # rather than deleting/bypassing it. Serialize this experiment's VM starts.
    provider_module.LOCK_TIMEOUT=1800
    from runtime_guard import install_docker_reads,startup_slot,create_named,start_known
    install_docker_reads()
    if not getattr(DockerProvider,"_repair2_init",False):
        original_init=DockerProvider.__init__
        def init(self,*args,**kwargs):
            original_init(self,*args,**kwargs)
            self.client.api.timeout=600
            self.environment['RAM_SIZE']='6G'
            self.environment['NETWORK']='user'
            self.environment['USER_PORTS']='5000,9222,8080'
        DockerProvider.__init__=init;DockerProvider._repair2_init=True
        original_create=DockerProvider._create_container
        def named_create(self,**kwargs):
            return create_named(self.client,"happysixd/osworld-docker",**kwargs)
        DockerProvider._create_container=named_create
        def used_ports(self):
            import psutil
            ports={c.laddr.port for c in psutil.net_connections(kind="inet") if c.laddr}
            for c in self.client.api.containers():
                ports.update(p["PublicPort"] for p in c.get("Ports",[]) if p.get("PublicPort"))
            return ports
        DockerProvider._get_used_ports=used_ports
    DockerProvider._repair1_readiness_cache=str(cache_dir)
    if not getattr(DockerProvider,'_repair1_readiness',False):
        def wait_ready(self,timeout=1200):
            import requests,time,json
            from qemu_frame import capture_frame
            started=time.monotonic();stable=0;samples=[]
            while time.monotonic()-started<timeout:
                try:
                    response=requests.get(f'http://127.0.0.1:{self.server_port}/platform',timeout=(4,8))
                    response.raise_for_status();Path(type(self)._repair1_readiness_cache,'frame-ready-progress.json').write_text(json.dumps(dict(phase='frame-capture',samples=samples[-10:])));frame=capture_frame(self.container);stable+=1
                    samples.append(dict(seconds=time.monotonic()-started,control_ready=True,frame_bytes=len(frame)))
                    if stable>=3:
                        Path(type(self)._repair1_readiness_cache,'vm-frame-readiness.json').write_text(json.dumps(dict(passed=True,model_calls=0,samples=samples)))
                        return True
                except Exception as exc:stable=0;samples.append(dict(seconds=time.monotonic()-started,error=type(exc).__name__,detail=str(exc)[:160]));Path(type(self)._repair1_readiness_cache,'frame-ready-progress.json').write_text(json.dumps(dict(phase='waiting-control-or-frame',samples=samples[-10:])))
                time.sleep(3)
            raise TimeoutError('Control API and VM display did not become ready')
        DockerProvider._wait_for_vm_ready=wait_ready
        DockerProvider._repair1_readiness=True
    if not getattr(DockerProvider,'_suz_start_serialized',False):
        original_start=DockerProvider.start_emulator
        def start_serialized(self,*args,**kwargs):
            with startup_slot('osworld-boot'):
                return original_start(self,*args,**kwargs)
        DockerProvider.start_emulator=start_serialized
        DockerProvider._suz_start_serialized=True
    if not getattr(DockerProvider,'_suz_cpu_only',False):
        original= DockerProvider._create_container
        def create_cpu(self,**kwargs):
            devices=kwargs.get('devices',[])
            if any('nvidia' in str(device).lower() or '/dev/dri' in str(device).lower() for device in devices):
                raise RuntimeError('GPU devices forbidden')
            kwargs.update(runtime='runc',nano_cpus=4_000_000_000,mem_limit='16g',tmpfs={'/storage':'rw,nosuid,size=64g,mode=755'},
                          labels={'experiment':'kam-stability-rollout-20261029','owner':'lizh639'})
            kwargs['volumes']={**kwargs.get('volumes',{}),'/data/share/lizh639/gui-methods-os-r13-20261028/install.sh':{'bind':'/run/install.sh','mode':'ro'}}
            kwargs['environment']={**kwargs.get('environment',{}),'NVIDIA_VISIBLE_DEVICES':'void','CUDA_VISIBLE_DEVICES':''}
            kwargs['ports']={key:('127.0.0.1',value) for key,value in kwargs.get('ports',{}).items()}
            return original(self,**kwargs)
        DockerProvider._create_container=create_cpu
        DockerProvider._suz_cpu_only=True
    from desktop_env.desktop_env import DesktopEnv
    images=list((ROOT/'vm').rglob('Ubuntu.qcow2'))
    if len(images)!=1:raise RuntimeError('Expected one verified official VM image')
    env=DesktopEnv(provider_name='docker',path_to_vm=str(images[0]),action_space='pyautogui',
        require_a11y_tree=False,require_terminal=False,headless=True,recording_update='off',
        cache_dir=str(cache_dir),screen_size=(1920,1080))
    from desktop_ready import wait_desktop_ready
    original_reset=env.reset
    def ready_reset(*args,**kwargs):
        task=kwargs.get('task_config') or next((x for x in args if isinstance(x,dict)),{})
        from network_gate import ensure_task_network
        ensure_task_network(env,task,Path(cache_dir)/'network-before-reset.json')
        obs=original_reset(*args,**kwargs)
        wait_desktop_ready(env,task,Path(cache_dir)/'desktop-ready.json')
        from network_gate import ensure_task_network
        ensure_task_network(env,task,Path(cache_dir)/'network-preflight.json')
        return env._get_obs()
    env.reset=ready_reset
    original_close=env.close
    def close_with_relay():
        try:return original_close()
        finally:
            relay=getattr(env,'_repair5_relay',None)
            if relay:relay.shutdown();relay.server_close()
    env.close=close_with_relay
    from qemu_frame import capture_frame
    env.controller.get_screenshot=lambda: capture_frame(env.provider.container)
    return env
