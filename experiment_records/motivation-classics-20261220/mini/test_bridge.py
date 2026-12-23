"""Offline acceptance. Uses fixed replies, a local disposable Git repo and real bash."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from .bridge import solve
from .upstream.default import Submitted


ROOT = Path(__file__).resolve().parent
SUBMIT = "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && git add -A && git diff --cached"


def action(command):
    return f"CHECK: Inspect the result.\n\n```bash\n{command}\n```"


def ok(output="ok"):
    return dict(output=output, returncode=0)


class BridgeTests(unittest.TestCase):
    def test_vendor(self):
        for name, expected in [
            ("default.py", "067b934a7ad2007644afb8bd15058447c67cc467"),
            ("swebench.yaml", "0df8c1eaf3a44b3c8082fd8b3188c9b6d09de968"),
        ]:
            source = (ROOT / "upstream" / name).read_text(encoding="utf-8").replace(
                "# Local adaptation: avoid package startup (dotenv, Rich, user configuration).\n"
                "from .protocols", "from minisweagent",
            ).encode()
            self.assertEqual(hashlib.sha1(b"blob %d\0" % len(source) + source).hexdigest(), expected)
        active = (ROOT / "agent.json").read_text(encoding="utf-8")
        self.assertNotIn("THOUGHT", active)
        self.assertIn(SUBMIT, json.loads(active)["instance_template"])

    def test_memory_single_difference_and_limit(self):
        first = []
        for memory in ("", "CHECK_ALIASES"):
            snapshots = []
            def reply(messages, i):
                snapshots.append((i, messages))
                return action("ls")
            result = solve("goal {{x}}", memory, reply, lambda _: ok(), 2)
            self.assertEqual([i for i, _ in snapshots], [0, 1])
            self.assertEqual([len(m) for _, m in snapshots], [2, 4])
            self.assertEqual((result["status"], result["steps"], result["patch"]), ("LimitsExceeded", 2, ""))
            first.append(snapshots[0][1])
        self.assertEqual(first[0][1], first[1][1])
        self.assertIn("goal {{x}}", first[0][1]["content"])
        self.assertNotIn("CHECK_ALIASES",first[0][0]["content"])
        self.assertTrue(first[1][0]["content"].startswith(first[0][0]["content"]))
        self.assertTrue(first[1][0]["content"].endswith("CHECK_ALIASES"))

    def test_format_error_and_output(self):
        commands = []
        def execute(command):
            commands.append(command)
            return dict(returncode=2, output="A" * 11000)
        result = solve("goal", "", lambda m, i: "bad format" if not i else action("cat long"), execute, 2)
        self.assertEqual(commands, ["cat long"])
        self.assertEqual(result["steps"], 2)
        self.assertIn("EXACTLY ONE", result["messages"][3]["content"])
        obs = result["messages"][5]["content"]
        self.assertIn("<returncode>2</returncode>", obs)
        self.assertIn("1000 characters elided", obs)

    def test_errors_propagate_once(self):
        for exc in [TimeoutError(), subprocess.TimeoutExpired("cmd", 2), ConnectionError(), Submitted("external")]:
            for where in ["query", "execute"]:
                calls = []
                def fail(*args):
                    calls.append(1)
                    raise exc
                with self.assertRaises(type(exc)) as raised:
                    solve("goal", "", fail if where == "query" else lambda m,i: action("ls"),
                          fail if where == "execute" else lambda _: ok(), 3)
                self.assertIs(raised.exception, exc)
                self.assertEqual(calls, [1])

    def test_invalid_callbacks(self):
        for query, command in [(lambda m,i: "", ok), (lambda m,i: action("ls"), lambda _: {"output": "x"})]:
            with self.assertRaises(ValueError):
                solve("goal", "", query, command, 1)
        with self.assertRaises(ValueError):
            solve("goal", "", None, None, 0)

    def test_real_git_submission(self):
        bash = (Path(shutil.which("git")).parents[1] / "bin" / "bash.exe"
                if os.name == "nt" else shutil.which("bash"))
        with tempfile.TemporaryDirectory(prefix="mini-offline-") as root:
            env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", BASH_ENV=os.devnull)
            def execute(command):
                p = subprocess.run([bash, "--noprofile", "--norc", "-c", command], cwd=root, env=env,
                                   capture_output=True, encoding="utf-8", timeout=30)
                if p.returncode:
                    self.fail(p.stderr)
                return dict(output=p.stdout, returncode=p.returncode)
            execute("git init -q && git config core.autocrlf false && printf 'old\\n' > demo.txt && "
                    "git add demo.txt && git -c user.name=offline -c user.email=offline@example.invalid "
                    "commit -qm init")
            actions = ["sed -i 's/old/new/' demo.txt", "grep -qx new demo.txt", SUBMIT]
            result = solve("Change old to new", "Verify output", lambda m,i: action(actions[i]), execute, 4)
            self.assertEqual((result["status"], result["steps"]), ("Submitted", 3))
            self.assertEqual(result["patch"], execute("git diff --cached")["output"])
            self.assertIn("-old\n+new\n", result["patch"])


if __name__ == "__main__":
    unittest.main()
