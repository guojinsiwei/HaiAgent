"""Fetch the live or final matched comparison using the pinned WZ7 report."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "SAGE_v6/experiments"))
from server_command import run

code = """
import json, sys
from pathlib import Path
root = Path('/data/share/lizh639/sage-v11-wz7-matched-baselines30-20261206')
sys.dont_write_bytecode = True
sys.path.insert(0, str(root))
from compare_recovered import snapshot
print(json.dumps(snapshot(root)))
"""

if __name__ == "__main__":
    report = json.loads(run(code, timeout=30))
    (HERE / "COMPARISON.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, ensure_ascii=False))
