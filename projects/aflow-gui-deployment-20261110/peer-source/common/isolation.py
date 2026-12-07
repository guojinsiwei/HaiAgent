"""Mandatory Linux kernel isolation plus bounded, capability-only JSON IPC.

Windows uses an installed WSL distribution for the candidate only. The trusted
broker and browser remain on Windows. The explicitly selected Landlock or
bubblewrap backend must succeed before candidate loading; failures stop execution.
"""
import ast
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import threading
from .budget import BudgetStop
from .records import ROOT

MAX_MESSAGE = 2 * 1024 * 1024


class IsolationUnavailable(RuntimeError):
    pass


def validate_source(graph, prompt, forbidden_literals=()):
    blocked_names = {"open", "exec", "eval", "compile", "__import__", "globals", "locals", "getattr", "setattr", "delattr", "input", "breakpoint", "help"}
    for source in (graph, prompt):
        if len(source.encode()) > 100000:
            raise ValueError("Candidate source exceeds size limit")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                if any(x.name not in {"prompt", "operators", "asyncio", "json", "math"} for x in node.names):
                    raise ValueError("Import outside public workflow library")
            if isinstance(node, ast.ImportFrom) and (node.level or node.module not in {"prompt", "operators", "asyncio", "json", "math"}):
                raise ValueError("Import outside public workflow library")
            if isinstance(node, ast.Name) and node.id in blocked_names:
                raise ValueError("Disallowed built-in")
            if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
                raise ValueError("Private attributes unavailable")
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if any(marker and marker in node.value for marker in forbidden_literals):
                    raise ValueError("Development task identifier/answer fingerprint hardcoded in source")
    graph_tree = ast.parse(graph)
    if not any(isinstance(node, ast.ClassDef) and node.name == "Workflow" for node in graph_tree.body):
        raise ValueError("Generated graph requires class Workflow")


def linux_path(path):
    path = Path(path).resolve()
    if os.name != "nt":
        return str(path)
    return "/mnt/" + path.drive[0].lower() + str(path)[2:].replace("\\", "/")


class Isolation:
    def __init__(self, config=None):
        self.config = config or {}

    def command(self, candidate):
        prefix = []
        if os.name == "nt":
            prefix = ["wsl.exe", "-d", self.config.get("wsl_distribution", "Ubuntu-24.04"), "--"]
            bwrap = self.config.get("bwrap") or linux_path(ROOT / ".tools/bubblewrap/usr/bin/bwrap")
        else:
            bwrap = self.config.get("bwrap") or shutil.which("bwrap")
            if not bwrap:
                private = ROOT / ".tools/bubblewrap/usr/bin/bwrap"
                bwrap = str(private) if private.is_file() else None
        backend = self.config.get("backend", "bubblewrap")
        if backend == "landlock":
            return prefix + ["/usr/bin/python3", "-I", "-S", "-u", linux_path(ROOT/"common/worker.py"),
                "--landlock", linux_path(Path(candidate)/"graph.py"), linux_path(Path(candidate)/"prompt.py")]
        if backend != "bubblewrap":
            raise ValueError("Unknown OS isolation backend")
        if not bwrap:
            raise IsolationUnavailable("bubblewrap is required; unsandboxed candidate execution is disabled")
        network_mode = self.config.get("network_mode", "namespace")
        if network_mode not in {"namespace", "seccomp"}:
            raise ValueError("Unknown isolation network mode")
        namespaces = ["--unshare-all"] if network_mode == "namespace" else ["--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--unshare-cgroup-try"]
        args = [bwrap, "--die-with-parent", "--new-session", *namespaces, "--cap-drop", "ALL",
            "--clearenv", "--setenv", "LANG", "C.UTF-8", "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
            "--ro-bind", "/usr", "/usr", "--ro-bind", "/lib", "/lib",
            "--ro-bind-try", "/lib64", "/lib64", "--proc", "/proc", "--dev", "/dev",
            "--tmpfs", "/tmp", "--dir", "/work", "--dir", "/candidate", "--chdir", "/work",
            "--ro-bind", linux_path(Path(candidate) / "graph.py"), "/candidate/graph.py",
            "--ro-bind", linux_path(Path(candidate) / "prompt.py"), "/candidate/prompt.py",
            "--ro-bind", linux_path(ROOT / "common/worker.py"), "/worker.py",
            "--", "/usr/bin/python3", "-I", "-S", "-u", "/worker.py"]
        if network_mode == "seccomp":
            # Some managed hosts forbid initializing loopback in a new net namespace.
            # Keep filesystem/process namespaces and enforce no network in a kernel BPF filter.
            return prefix + ["/usr/bin/python3", "-I", "-S", linux_path(ROOT/"common/sandbox_launcher.py")] + args
        return prefix + args

    def run(self, candidate, task, broker, validate=True):
        candidate = Path(candidate)
        if validate:
            validate_source((candidate/"graph.py").read_text(), (candidate/"prompt.py").read_text())
        try:
            process = subprocess.Popen(self.command(candidate), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, env={k:v for k,v in os.environ.items() if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "USERPROFILE", "LOCALAPPDATA", "TEMP", "TMP", "WSL_INTEROP"}})
        except OSError as exc:
            raise IsolationUnavailable("Cannot launch candidate OS isolation") from exc
        messages, stderr_parts = queue.Queue(maxsize=8), []
        stopping = threading.Event()

        def enqueue(line):
            while not stopping.is_set():
                try:
                    messages.put(line, timeout=0.1)
                    return True
                except queue.Full:
                    pass
            return False

        def read_messages():
            try:
                while True:
                    line = process.stdout.readline(MAX_MESSAGE + 1)
                    if not line:
                        break
                    if not enqueue(line) or len(line) > MAX_MESSAGE:
                        break
            except (ValueError, OSError):
                pass
            finally:
                enqueue(None)

        def drain_stderr():
            retained = 0
            while True:
                chunk = process.stderr.read(4096)
                if not chunk:
                    return
                if retained < 65536:
                    stderr_parts.append(chunk)
                    retained += len(chunk)

        reader = threading.Thread(target=read_messages, daemon=True)
        error_reader = threading.Thread(target=drain_stderr, daemon=True)
        reader.start()
        error_reader.start()

        def send(value):
            process.stdin.write((json.dumps(value, ensure_ascii=False) + "\n").encode())
            process.stdin.flush()

        try:
            send({"task": task})
            while True:
                if broker.remaining() <= 0:
                    raise BudgetStop("Candidate process wall-time exhausted")
                try:
                    line = messages.get(timeout=min(0.2, broker.remaining()))
                except queue.Empty:
                    continue
                if line is None:
                    process.wait(timeout=2)
                    error_reader.join(timeout=2)
                    detail = b"".join(stderr_parts).decode(errors="replace")
                    raise IsolationUnavailable("Candidate exited without completion: " + detail[:2000])
                if len(line) > MAX_MESSAGE:
                    raise ValueError("IPC message too large")
                request = json.loads(line)
                if request.get("event") == "done":
                    if not broker.finished:
                        raise ValueError("Workflow returned without ctx.finish()")
                    return {"status": "finished"}
                if request.get("event") == "error":
                    raise ValueError("Candidate error: " + str(request.get("detail", ""))[:2000])
                if request.get("event") == "isolation_error":
                    raise IsolationUnavailable(str(request.get("detail", "Isolation setup failed")))
                try:
                    result = broker.dispatch(request["method"], request.get("args", {}))
                    send({"ok": True, "result": result})
                except (ValueError, PermissionError) as exc:
                    send({"ok": False, "error": type(exc).__name__, "detail": str(exc)})
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)
            stopping.set()
            reader.join(timeout=2)
            error_reader.join(timeout=2)
            for stream in (process.stdin, process.stdout, process.stderr):
                stream.close()
