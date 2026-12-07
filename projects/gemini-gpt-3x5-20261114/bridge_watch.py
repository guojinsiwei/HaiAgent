"""Maintain the two dedicated SSH forwards and recover abandoned socket names."""
from pathlib import Path
import subprocess
import threading
import time

ROOT = Path(__file__).resolve().parent
LOCAL = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=12",
         "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3",
         "-o", "ExitOnForwardFailure=yes"]
SURF = "/mnt/data3/surf3/gemini-gpt-3x5-20261114/relay-network/"
WZ = "/data/share/lizh639/gemini-gpt-3x5-20261114/relay-network/"
SCHOOL = ["-i", str(Path.home()/".ssh/cubestudio_notebook"), "lizh639@172.16.156.27"]


def maintain(destination, path, forwards):
    probe = """from pathlib import Path
import errno, os, socket, sys
p=Path(sys.argv[1])
assert p.parent.stat().st_uid==os.getuid() and p.parent.stat().st_mode&0o077==0
if p.is_socket():
 st=p.lstat()
 assert st.st_uid==os.getuid()
 with socket.socket(socket.AF_UNIX) as sock:
  sock.settimeout(2)
  try: sock.connect(str(p))
  except ConnectionRefusedError:
   if p.is_socket() and p.lstat().st_ino==st.st_ino: p.unlink()
  else: sys.exit(3)
"""
    while True:
        state = subprocess.run([*LOCAL, *destination, "python3 -B - " + path],
                               input=probe.encode(), timeout=30).returncode
        if state == 0:
            subprocess.run([*LOCAL, "-NT", *forwards, *destination])
        time.sleep(5)


def watch(destination, path, forwards):
    while True:
        try:
            maintain(destination, path, forwards)
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(type(exc).__name__, flush=True)
            time.sleep(5)


if __name__ == "__main__":
    import msvcrt
    import sys
    school_egress=sys.argv[1:]==["school-egress"]
    lock = (ROOT / ("school-egress.lock" if school_egress else "bridge-watch.lock")).open("a+b")
    lock.seek(0)
    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    if school_egress:
        def school_provider():
            while True:
                subprocess.run([*LOCAL, "-NT", "-L", "127.0.0.1:18445:api-us.relaycore.cn:443", *SCHOOL])
                time.sleep(5)
        threading.Thread(target=school_provider, daemon=True).start()
        watch(["surf3-new"], SURF + "provider-wz.sock",
              ["-R", SURF + "provider-wz.sock:127.0.0.1:18445"])
        sys.exit()
    # Separate connections keep meter streams independent of the API egress.
    def local_forward():
        while True:
            subprocess.run([*LOCAL, "-NT", "-L", "127.0.0.1:18444:" + SURF + "meter-hub.sock", "surf3-new"])
            time.sleep(5)
    threading.Thread(target=local_forward, daemon=True).start()
    threading.Thread(target=watch, args=(SCHOOL, WZ + "meter.sock",
                     ["-R", WZ + "meter.sock:127.0.0.1:18444"]), daemon=True).start()
    # relay_egress already owns the API SSH process. Repair its stale name only.
    while True:
        try:
            subprocess.run([*LOCAL, "surf3-new", "python3 -B -"], input=(
                "import socket,os\nfrom pathlib import Path\np=Path('" + SURF + "provider-proxy.sock')\n"
                "if p.is_socket() and p.lstat().st_uid==os.getuid() and p.parent.stat().st_mode&0o077==0:\n"
                " inode=p.lstat().st_ino\n with socket.socket(socket.AF_UNIX) as s:\n  s.settimeout(2)\n"
                "  try:s.connect(str(p))\n  except ConnectionRefusedError:\n"
                "   if p.is_socket() and p.lstat().st_ino==inode:p.unlink()\n"
            ).encode(), timeout=25)
        except (OSError, subprocess.TimeoutExpired):
            pass
        time.sleep(30)
