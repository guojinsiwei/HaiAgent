"""Minimal isolated-mode JSON RPC worker (development defense, not OS sandbox)."""
import json
import sys


class Context:
    __slots__ = ("_sequence",)

    def __init__(self):
        self._sequence = 0

    def _request(self, method, params):
        self._sequence += 1
        packet = {"kind": "rpc", "sequence": self._sequence, "method": method, "params": params}
        sys.stdout.write(json.dumps(packet, ensure_ascii=True, allow_nan=False) + "\n")
        sys.stdout.flush()
        line = sys.stdin.readline()
        if not line:
            raise RuntimeError("trusted parent disconnected")
        return json.loads(line)["result"]

    def observe(self):
        return self._request("observe", {})

    def act(self, action):
        if isinstance(action, dict) and action.get("type") == "finish":
            return self.finish(action.get("answer"))
        return self._request("act", {"action": action})

    def llm(self, role, messages, images=None, response_schema=None):
        return self._request("llm", {"role": role, "messages": messages,
                                     "images": images, "response_schema": response_schema})

    def finish(self, answer=None):
        return self._request("finish", {"answer": answer})


def _audit(event, args):
    if (event == "open" or event == "import" or event.startswith(("os.", "subprocess.", "socket.", "ctypes.", "winreg.", "shutil.", "pathlib."))):
        raise PermissionError("worker host capability denied")


def main():
    bootstrap = json.loads(sys.stdin.readline())
    candidate = compile(bootstrap["code"], "<candidate>", "exec")
    safe = {"len": len, "range": range, "enumerate": enumerate, "zip": zip,
            "min": min, "max": max, "sum": sum, "sorted": sorted, "reversed": reversed,
            "any": any, "all": all, "abs": abs, "round": round,
            "str": str, "int": int, "float": float, "bool": bool,
            "list": list, "dict": dict, "tuple": tuple, "set": set,
            "isinstance": isinstance, "Exception": Exception, "ValueError": ValueError,
            "TypeError": TypeError, "KeyError": KeyError, "RuntimeError": RuntimeError}
    namespace = {"__builtins__": safe}
    sys.addaudithook(_audit)
    try:
        exec(candidate, namespace, namespace)
        namespace["run"](bootstrap["task"], Context())
        result = {"status": "program_error", "error_kind": "candidate_error", "error": "candidate returned without ctx.finish()"}
    except BaseException as exc:
        result = {"status": "program_error", "error_kind": "candidate_error", "error": type(exc).__name__ + ": " + str(exc)[:1000]}
    sys.stdout.write(json.dumps({"kind": "result", "result": result}, ensure_ascii=True) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
