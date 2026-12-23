"""Offline conversion of Google's SWE agent prompts. PyYAML is only needed here."""
import json
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parent
EDITS = {
    "Include a THOUGHT section before your command where you explain your reasoning process.":
        "Before your command, give one short CHECK line naming an observable goal. "
        "For any memory items, briefly mark use or skip on that line. Give no reasoning transcript.",
    "THOUGHT: Your reasoning and analysis here": "CHECK: Your observable goal here",
    "think and issue ONE command, see its result, then think and issue":
        "issue ONE command, see its result, then issue",
    "Include a THOUGHT section explaining your reasoning and what you're trying to accomplish":
        "State a short CHECK naming what the command should accomplish or verify",
    "A **THOUGHT** section where you explain your reasoning and plan":
        "One short **CHECK** line naming the observable goal",
    "THOUGHT: Here I explain my reasoning process, analysis of the current situation,\n"
    "and what I'm trying to accomplish with the command below.":
        "CHECK: Name the expected change or observation.",
    "Your response SHOULD include a THOUGHT section explaining your reasoning":
        "Your response SHOULD include one short CHECK line",
    "THOUGHT: I need to understand the structure of the repository first. Let me check what files "
    "are in the current directory to get a better understanding of the codebase.":
        "CHECK: List the top-level entries in the repository.",
    "THOUGHT: I need to examine the codebase and then look at a specific file. "
    "I'll run multiple commands to do this.":
        "CHECK: List repository entries and inspect a file.",
    "Here are some thoughts about why you want to perform the action.":
        "CHECK: Name the observable goal.",
}


def main():
    cfg = yaml.safe_load((ROOT / "upstream/swebench.yaml").read_text(encoding="utf-8"))["agent"]
    for old, new in EDITS.items():
        keys = [k for k, v in cfg.items() if isinstance(v, str) and old in v]
        if len(keys) != 1:
            raise ValueError(f"Unexpected source template for {old!r}")
        key = keys[0]
        cfg[key] = cfg[key].replace(old, new)
    (ROOT / "agent.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
