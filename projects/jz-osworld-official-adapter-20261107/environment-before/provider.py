import logging
import os
import platform
import re
import time
import docker
import psutil
import requests
from filelock import FileLock
from pathlib import Path
from urllib.parse import urlsplit

from desktop_env.providers.base import Provider

logger = logging.getLogger("desktopenv.providers.docker.DockerProvider")
logger.setLevel(logging.INFO)

WAIT_TIME = 3
RETRY_INTERVAL = 1
LOCK_TIMEOUT = 240


class PortAllocationError(Exception):
    pass


def _is_unsupported_capabilities_error(error: Exception) -> bool:
    # Only an explicitly rejected create is safe to retry. Do not interpret
    # missing metadata, policy denials, or failures in later API calls as one.
    response = getattr(error, "response", None)
    if response is None or response.status_code not in (400, 501):
        return False
    try:
        path = urlsplit(response.url or "").path
    except (TypeError, ValueError):
        return False
    if not path.endswith("/containers/create"):
        return False
    explanation = str(getattr(error, "explanation", "")).lower()
    # Recognize the rejection reported in #200 without matching unrelated
    # "not supported" text elsewhere in an error that mentions capabilities.
    return re.fullmatch(
        r"\s*(?:invalid create request:\s*)?(?:linux\s+)?capabilities"
        r"(?:\s+setting)?\s+(?:(?:is|are)\s+)?not\s+supported[.!]?\s*",
        explanation,
    ) is not None


class DockerProvider(Provider):
    def __init__(self, region: str):
        self.client = docker.from_env(timeout=120)
        self.server_port = None
        self.vnc_port = None
        self.chromium_port = None
        self.vlc_port = None
        self.container = None
        self.environment = {"DISK_SIZE": "32G", "RAM_SIZE": "4G", "CPU_CORES": "4",
                            "NVIDIA_VISIBLE_DEVICES": "void", "CUDA_VISIBLE_DEVICES": "",
                            "LIBGL_ALWAYS_SOFTWARE": "1"}  # Modify if needed

        temp_dir = Path(os.getenv('TEMP') if platform.system() == 'Windows' else '/tmp')
        self.lock_file = temp_dir / "docker_port_allocation.lck"
        self.lock_file.parent.mkdir(parents=True, exist_ok=True)

    def _get_used_ports(self):
        """Get all currently used ports (both system and Docker)."""
        # Get system ports
        system_ports = set(conn.laddr.port for conn in psutil.net_connections())
        
        # Get Docker container ports
        docker_ports = set()
        for container in self.client.containers.list():
            ports = container.attrs['NetworkSettings']['Ports']
            if ports:
                for port_mappings in ports.values():
                    if port_mappings:
                        docker_ports.update(int(p['HostPort']) for p in port_mappings)
        
        return system_ports | docker_ports

    def _get_available_port(self, start_port: int) -> int:
        """Find next available port starting from start_port."""
        used_ports = self._get_used_ports()
        port = start_port
        while port < 65354:
            if port not in used_ports:
                return port
            port += 1
        raise PortAllocationError(f"No available ports found starting from {start_port}")

    def _wait_for_vm_ready(self, timeout: int = 600):
        """Wait for VM to be ready by checking screenshot endpoint."""
        start_time = time.time()
        
        def check_screenshot():
            try:
                response = requests.get(
                    f"http://localhost:{self.server_port}/screenshot",
                    timeout=(10, 10)
                )
                return response.status_code == 200
            except Exception:
                return False

        while time.time() - start_time < timeout:
            if check_screenshot():
                return True
            logger.info("Checking if virtual machine is ready...")
            time.sleep(RETRY_INTERVAL)
        
        raise TimeoutError("VM failed to become ready within timeout period")

    def _create_container(self, **kwargs):
        # Preserve containers.run's pull-on-missing-image behavior while keeping
        # start separate so its failures can be cleaned up without replaying create.
        image = "happysixd/osworld-docker"
        try:
            return self.client.containers.create(image, **kwargs)
        except docker.errors.ImageNotFound:
            self.client.images.pull(image)
            return self.client.containers.create(image, **kwargs)

    def start_emulator(self, path_to_vm: str, headless: bool, os_type: str):
        # Use a single lock for all port allocation and container startup
        lock = FileLock(str(self.lock_file), timeout=LOCK_TIMEOUT)
        
        try:
            with lock:
                # Allocate all required ports
                used_ports = self._get_used_ports()

                def allocate(start):
                    for port in range(start, 65354):
                        if port not in used_ports:
                            used_ports.add(port)
                            return port
                    raise PortAllocationError(f"No available ports found starting from {start}")

                self.vnc_port = allocate(8006)
                self.server_port = allocate(5000)
                self.chromium_port = allocate(9222)
                self.vlc_port = allocate(8080)

                # Start container while still holding the lock
                # Check if KVM is available
                devices = []
                if os.path.exists("/dev/kvm"):
                    devices.append("/dev/kvm")
                    logger.info("KVM device found, using hardware acceleration")
                else:
                    self.environment["KVM"] = "N"
                    logger.warning("KVM device not found, running without hardware acceleration (will be slower)")

                create_kwargs = {
                    "environment": self.environment,
                    "cap_add": ["NET_ADMIN"],
                    "devices": devices,
                    "runtime": "runc",
                    "nano_cpus": 4_000_000_000,
                    "mem_limit": "6g",
                    "labels": {"org.jz.experiment": "osworld-online-cpu-200"},
                    "volumes": {
                        os.path.abspath(path_to_vm): {
                            "bind": "/System.qcow2",
                            "mode": "ro"
                        }
                    },
                    "ports": {
                        8006: self.vnc_port,
                        5000: self.server_port,
                        9222: self.chromium_port,
                        8080: self.vlc_port
                    },
                    "detach": True
                }
                try:
                    self.container = self._create_container(**create_kwargs)
                except docker.errors.APIError as e:
                    if not _is_unsupported_capabilities_error(e):
                        raise
                    logger.warning(
                        "Docker does not support Linux capabilities; retrying with "
                        "user-mode networking and OSWorld service port forwarding."
                    )
                    create_kwargs.pop("cap_add")
                    # The shipped image's user-mode network only forwards SSH/RDP
                    # by default. Docker's published ports alone do not forward
                    # traffic through QEMU to the guest API, Chrome, or VLC.
                    environment = dict(self.environment)
                    user_ports = environment.get("USER_PORTS", "").replace(",", " ").split()
                    for port in ("5000", "9222", "8080"):
                        if port not in user_ports:
                            user_ports.append(port)
                    environment["NETWORK"] = "user"
                    environment["USER_PORTS"] = ",".join(user_ports)
                    create_kwargs["environment"] = environment
                    self.container = self._create_container(**create_kwargs)

                # Retain the container before starting it. A failed start must
                # never trigger another create, and must not leak this container.
                self.container.start()

            logger.info(f"Started container with ports - VNC: {self.vnc_port}, "
                       f"Server: {self.server_port}, Chrome: {self.chromium_port}, VLC: {self.vlc_port}")

            # Wait for VM to be ready
            self._wait_for_vm_ready()

        except Exception:
            # Clean up if anything goes wrong
            if self.container:
                try:
                    self.container.remove(force=True, v=True)
                except docker.errors.NotFound:
                    self.container = None
                except Exception:
                    logger.exception("Failed to remove container after startup failure")
                else:
                    self.container = None
            raise

    def get_ip_address(self, path_to_vm: str) -> str:
        if not all([self.server_port, self.chromium_port, self.vnc_port, self.vlc_port]):
            raise RuntimeError("VM not started - ports not allocated")
        return f"localhost:{self.server_port}:{self.chromium_port}:{self.vnc_port}:{self.vlc_port}"

    def save_state(self, path_to_vm: str, snapshot_name: str):
        raise NotImplementedError("Snapshots not available for Docker provider")

    def revert_to_snapshot(self, path_to_vm: str, snapshot_name: str):
        self.stop_emulator(path_to_vm)

    def stop_emulator(self, path_to_vm: str, region=None, *args, **kwargs):
        # Note: region parameter is ignored for Docker provider
        # but kept for interface consistency with other providers
        if self.container:
            logger.info("Stopping VM...")
            try:
                self.container.stop()
                self.container.remove(v=True)
                time.sleep(WAIT_TIME)
            except Exception as e:
                logger.error(f"Error stopping container: {e}")
            finally:
                self.container = None
                self.server_port = None
                self.vnc_port = None
                self.chromium_port = None
                self.vlc_port = None

# JZ bounded boot admission: eight task slots, at most two concurrent VM boots.
# CPU-only configuration above remains unchanged.
_original_start_emulator = DockerProvider.start_emulator

def _bounded_start_emulator(self, *args, **kwargs):
    import fcntl
    deadline = time.monotonic() + 2400
    while time.monotonic() < deadline:
        for slot in range(2):
            gate = open("/tmp/jz-osworld-cpu-boot-%s.lock" % slot, "a")
            try:
                fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                gate.close()
                continue
            try:
                return _original_start_emulator(self, *args, **kwargs)
            finally:
                gate.close()
        time.sleep(2)
    raise TimeoutError("OSWorld CPU boot admission queue timed out")

DockerProvider.start_emulator = _bounded_start_emulator
