"""This standalone file is the only trusted adapter code mounted in the candidate."""
import asyncio
import importlib.util
import json
import resource
import sys
import types
from pathlib import Path

resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
resource.setrlimit(resource.RLIMIT_NPROC, (32, 32))
resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
resource.setrlimit(resource.RLIMIT_FSIZE, (8 * 1024**2, 8 * 1024**2))


def emit(value):
    print(json.dumps(value), flush=True)


class Context:
    async def rpc(self, method, **args):
        emit({"method": method, "args": args})
        line = sys.stdin.readline(2 * 1024**2 + 1)
        result = json.loads(line)
        if not result["ok"]:
            raise RuntimeError(result.get("error", "BrokerError") + ": " + result.get("detail", ""))
        return result["result"]

    async def observe(self):
        return await self.rpc("observe")

    async def llm(self, role, messages, images=None, response_schema=None):
        return await self.rpc("llm", role=role, messages=messages, images=images or [], response_schema=response_schema)

    async def act(self, action):
        return await self.rpc("act", action=action)

    async def finish(self, answer=None):
        return await self.rpc("finish", answer=answer)


class Custom:
    def __init__(self, ctx, role="Custom"):
        self.ctx, self.role = ctx, role

    async def __call__(self, input, instruction="", images=None):
        return await self.ctx.llm(self.role, [{"role": "system", "content": instruction},
            {"role": "user", "content": json.dumps(input)}], images=images)


class Review(Custom):
    def __init__(self, ctx):
        super().__init__(ctx, "Review")


class Ensemble(Custom):
    def __init__(self, ctx):
        super().__init__(ctx, "Ensemble")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


candidate_started = False
try:
    initial = json.loads(sys.stdin.readline())
    graph_path, prompt_path = "/candidate/graph.py", "/candidate/prompt.py"
    if len(sys.argv) == 4 and sys.argv[1] == "--landlock":
        graph_path, prompt_path = sys.argv[2:]
        graph_source = Path(graph_path).read_text(encoding="utf-8")
        prompt_source = Path(prompt_path).read_text(encoding="utf-8")
        security_path = str(Path(__file__).with_name("sandbox_security.py"))
        security = load("sandbox_security", security_path)
        # Candidate source is captured before lockdown, then loaded from memory.
        # No project directory or individual host file needs any filesystem grant.
        security.restrict([])
    operators = types.ModuleType("operators")
    operators.Custom, operators.Review, operators.Ensemble = Custom, Review, Ensemble
    sys.modules["operators"] = operators
    candidate_started = True
    if len(sys.argv) == 4 and sys.argv[1] == "--landlock":
        for name, source in (("prompt",prompt_source),("graph",graph_source)):
            module = types.ModuleType(name)
            sys.modules[name] = module
            exec(compile(source,"<candidate-"+name+">","exec"),module.__dict__)
        graph = sys.modules["graph"]
    else:
        load("prompt", prompt_path)
        graph = load("graph", graph_path)
    asyncio.run(graph.Workflow().run(initial["task"], Context()))
    emit({"event": "done"})
except BaseException as exc:
    emit({"event": "error" if candidate_started else "isolation_error", "detail": type(exc).__name__ + ": " + str(exc)[:1500]})
    sys.exit(1)
