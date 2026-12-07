"""Persistent run records and separately accounted project/assistance usage."""
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from uuid import uuid4
from time import time


def write_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
    temporary.replace(path)


class Trace:
    def __init__(self, directory, save_frames=True):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=False)
        self.run_id = uuid4().hex
        self.save_frames = save_frames

    def event(self, event, **values):
        with (self.directory / "events.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(dict(event=event, at=time(), **values), ensure_ascii=False) + "\n")
            f.flush()
            if event in {"request","reply","dispatch","benchmark_error"}:
                os.fsync(f.fileno())

    def finish(self, value):
        write_json(self.directory / "result.json",value)


@dataclass
class Result:
    status: str = "running"
    detail: str = ""
    answer: str | None = None
    actions: int = 0
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    unknown_usage: int = 0
    role_calls: dict = field(default_factory=dict)
    repair_calls: int = 0
    repaired_actions: int = 0
    repaired_role_replies: int = 0
    repair_input_tokens: int = 0
    repair_output_tokens: int = 0
    repair_unknown_usage: int = 0

    @property
    def tokens(self):
        return None if self.unknown_usage else self.input_tokens + self.output_tokens

    @property
    def project_calls(self):
        return self.calls - self.repair_calls

    @property
    def project_tokens(self):
        if self.unknown_usage - self.repair_unknown_usage:
            return None
        return self.input_tokens + self.output_tokens - self.repair_input_tokens - self.repair_output_tokens

    def accounting(self):
        return dict(project_calls=self.project_calls, project_tokens=self.project_tokens,
                    assistance_calls=self.repair_calls,
                    assistance_tokens=None if self.repair_unknown_usage else self.repair_input_tokens + self.repair_output_tokens,
                    total_calls=self.calls, total_tokens=self.tokens)
