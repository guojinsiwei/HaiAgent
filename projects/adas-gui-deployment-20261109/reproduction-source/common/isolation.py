"""Restricted offline subprocess execution, NOT a production security sandbox.

No verified OS sandbox is provided. Live execution must fail closed elsewhere.
"""
import ast
import json
import math
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time

from .budget import BudgetExceeded


_FORBIDDEN_NAMES = {
    "open", "eval", "exec", "compile", "input", "print", "breakpoint", "help",
    "globals", "locals", "vars", "dir", "getattr", "setattr", "delattr", "hasattr",
    "type", "object", "super", "classmethod", "staticmethod", "property", "memoryview",
    "__import__", "exit", "quit", "copyright", "license",
}
_METHODS = {
    "observe", "llm", "act", "finish", "get", "keys", "values", "items", "copy",
    "update", "setdefault", "pop", "popitem", "clear", "append", "extend", "insert",
    "remove", "reverse", "sort", "count", "index", "lower", "upper", "casefold",
    "strip", "lstrip", "rstrip", "split", "rsplit", "splitlines", "join", "replace",
    "startswith", "endswith", "find", "rfind", "isdigit", "isalpha", "isalnum",
    "isspace", "capitalize", "title", "removeprefix", "removesuffix", "add", "discard",
    "union", "intersection", "difference", "issubset", "issuperset",
}


def validate_candidate(code):
    """Reject imports, reflection and host APIs; accept a synchronous run(task, ctx)."""
    if not isinstance(code, str) or len(code.encode("utf-8")) > 200_000:
        raise ValueError("candidate source must be a string of at most 200000 bytes")
    try:
        tree = ast.parse(code)
    except (SyntaxError, RecursionError) as exc:
        raise ValueError("invalid candidate Python syntax") from exc
    runs = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "run"]
    if len(runs) != 1:
        raise ValueError("candidate must define exactly one run(task, ctx)")
    args = runs[0].args
    if ([arg.arg for arg in args.args] != ["task", "ctx"] or args.posonlyargs or
            args.vararg or args.kwarg or args.kwonlyargs or args.defaults):
        raise ValueError("entrypoint must be run(task, ctx)")
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            continue
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            try:
                ast.literal_eval(node.value)
            except (ValueError, TypeError, RecursionError) as exc:
                raise ValueError("top-level assignments must contain literal data") from exc
            continue
        raise ValueError("only functions and literal assignments are allowed at module level")
    forbidden_nodes = (ast.Import, ast.ImportFrom, ast.ClassDef, ast.AsyncFunctionDef,
                       ast.Await, ast.AsyncFor, ast.AsyncWith, ast.Global, ast.Nonlocal,
                       ast.With, ast.Delete, ast.Yield, ast.YieldFrom)
    for node in ast.walk(tree):
        if isinstance(node, forbidden_nodes):
            raise ValueError("forbidden candidate syntax: " + type(node).__name__)
        if isinstance(node, (ast.Name, ast.arg)):
            name = node.id if isinstance(node, ast.Name) else node.arg
            if name.startswith("_") or name in _FORBIDDEN_NAMES:
                raise ValueError("forbidden candidate name: " + name)
        if isinstance(node, ast.FunctionDef) and (node.name.startswith("_") or node.name in _FORBIDDEN_NAMES or node.decorator_list):
            raise ValueError("private functions and decorators are forbidden")
        if isinstance(node, ast.Attribute) and node.attr not in _METHODS:
            raise ValueError("forbidden attribute: " + node.attr)
    return True


def run_candidate(code, task, handler, timeout=10.0) -> dict:
    try:
        validate_candidate(code)
        if not isinstance(task, dict):
            raise ValueError("public task must be an object")
        if not callable(handler):
            raise ValueError("handler must be callable")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be positive and finite")
        bootstrap = json.dumps({"code": code, "task": task}, ensure_ascii=True, allow_nan=False) + "\n"
    except (ValueError, TypeError) as exc:
        return {"status": "program_error", "error_kind": "candidate_error", "error": str(exc)}
    worker = Path(__file__).with_name("worker.py").resolve()
    # Python starts without site packages, Python environment variables or the
    # workspace on sys.path. Preserve only Windows loader essentials.
    environment = {key: os.environ[key] for key in ("SystemRoot", "WINDIR") if key in os.environ}
    lines = queue.Queue()
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="adas-worker-") as folder:
        process = subprocess.Popen([sys.executable, "-I", "-S", str(worker)],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True,
                                   encoding="utf-8", env=environment, cwd=folder,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        def reader():
            try:
                for line in process.stdout:
                    lines.put(line)
            finally:
                lines.put(None)
        thread = threading.Thread(target=reader, daemon=True)
        thread.start()
        try:
            process.stdin.write(bootstrap)
            process.stdin.flush()
            expected_sequence = 1
            while True:
                remaining = timeout - (time.monotonic() - started)
                if remaining <= 0:
                    return {"status": "timeout", "error": "candidate execution timed out"}
                try:
                    line = lines.get(timeout=remaining)
                except queue.Empty:
                    return {"status": "timeout", "error": "candidate execution timed out"}
                if line is None:
                    return {"status": "program_error", "error_kind": "candidate_error", "error": "worker exited without finish"}
                if len(line) > 4_000_000:
                    return {"status": "program_error", "error_kind": "candidate_error", "error": "worker message exceeds limit"}
                try:
                    message = json.loads(line)
                except (ValueError, TypeError):
                    return {"status": "program_error", "error_kind": "candidate_error", "error": "invalid worker protocol"}
                if message.get("kind") == "result":
                    return message["result"]
                if message.get("kind") != "rpc" or message.get("sequence") != expected_sequence or message.get("method") not in {"observe", "act", "llm", "finish"} or not isinstance(message.get("params"), dict):
                    return {"status": "program_error", "error_kind": "candidate_error", "error": "forbidden worker request"}
                expected_sequence += 1
                method, params = message["method"], message["params"]
                try:
                    response = handler(method, params)
                except BudgetExceeded as exc:
                    return {"status": "budget_stop", "error": str(exc)}
                except (ValueError, TypeError, KeyError) as exc:
                    return {"status": "program_error", "error_kind": "interface_error", "error": "RPC interface error: " + type(exc).__name__}
                except Exception as exc:
                    # Never return trusted exception text, which could contain credentials.
                    return {"status": "program_error", "error_kind": "environment_error", "error": "trusted service failed: " + type(exc).__name__}
                if method == "finish" or (method == "act" and params.get("action", {}).get("type") == "finish"):
                    answer = params.get("answer") if method == "finish" else params["action"].get("answer")
                    return {"status": "finished", "answer": answer}
                if time.monotonic() - started >= timeout:
                    return {"status": "timeout", "error": "candidate execution timed out"}
                try:
                    process.stdin.write(json.dumps({"result": response}, ensure_ascii=True, allow_nan=False) + "\n")
                    process.stdin.flush()
                except (OSError, ValueError, TypeError):
                    return {"status": "program_error", "error_kind": "environment_error", "error": "RPC response unavailable"}
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)
            process.stdin.close()
            thread.join(timeout=1)
            process.stdout.close()
