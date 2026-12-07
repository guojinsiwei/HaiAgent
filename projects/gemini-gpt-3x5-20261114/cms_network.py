"""Allocate a small private subnet for each WZ7 Shopping Admin clone."""
import ipaddress
import json
import subprocess
import fcntl
import os
from pathlib import Path
import time


def admit(root):
    directory = root / "wz-active-slots"
    directory.mkdir(exist_ok=True)
    # Pin the rollout boundary once. Existing workers finish in their own slots.
    boundary = directory / "rollout-ticks"
    cutoff = int(boundary.read_text())
    if int(Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()[19]) <= cutoff:
        return None
    while not (root / "STOP").exists():
        inherited = 0
        for cmd in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                if os.fsencode(root / "vab.py") not in cmd.read_bytes().split(b"\0"):
                    continue
                start = int((cmd.parent / "stat").read_text().rsplit(")", 1)[1].split()[19])
                inherited += start <= cutoff
            except (ProcessLookupError, FileNotFoundError, PermissionError):
                continue
        for slot in range(max(0, 36-inherited)):
            handle = (directory / str(slot)).open("a")
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                handle.close()
                continue
            return handle
        time.sleep(3)
    raise SystemExit("Stopped before WZ7 admission")


def configure(site):
    original = site.docker

    def docker(*args, **kwargs):
        if args[:3] != ("network", "create", "--internal"):
            return original(*args, **kwargs)
        # Other experiments use adjacent ranges. Ignore the default route,
        # but keep every explicit route, including those on other interfaces.
        routes = json.loads(subprocess.check_output(["ip", "-j", "-4", "route", "show", "table", "all"]))
        occupied = [ipaddress.ip_network(entry["dst"], strict=False) for entry in routes
                    if entry.get("dst", "default") != "default"]
        for subnet in ipaddress.ip_network("10.253.64.0/22").subnets(new_prefix=28):
            if any(subnet.overlaps(net) for net in occupied):
                continue
            try:
                return original(*args[:3], "--subnet", str(subnet), *args[3:], **kwargs)
            except subprocess.CalledProcessError as error:
                if "overlap" not in str(error.stderr).lower():
                    raise
        raise RuntimeError("No unused Shopping Admin subnet available")

    site.docker = docker
    return site
