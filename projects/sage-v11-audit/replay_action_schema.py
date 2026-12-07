"""Replay every final failed single-action retry with the recorded screenshot dimensions."""
from dataclasses import asdict
from io import BytesIO
import json
from pathlib import Path
import sys

from PIL import Image

HERE = Path(__file__).resolve().parent
for version in (9, 10, 11):
    sys.path.insert(0, str(HERE.parents[1] / f"SAGE_v{version}" / "src"))
from sage9.actions import single_action_retry as old9
from sage10.actions import single_action_retry as old10
from sage11.actions import single_action_retry as fixed

cases = json.loads((HERE / "aggregate.json").read_bytes())["cases"]
rows = []
for episode in cases:
    errors = episode["last_invalid"]
    if not errors or not errors[-1].get("second_proposal"):
        continue
    proposal = errors[-1]
    canvas = BytesIO()
    Image.new("RGB", tuple(proposal["frame_size"])).save(canvas, format="PNG")
    row = {"arm": episode["arm"], "index": episode["index"], "task": episode["task"],
           "request": proposal["request"], "source_frame": proposal["frame"], "dimensions": proposal["frame_size"]}
    for field, parser in (("original", old9 if episode["arm"] == "v9" else old10), ("v11", fixed)):
        try:
            row[field] = asdict(parser(proposal["text"], canvas.getvalue()))
        except ValueError as exc:
            row[field] = {"rejected": str(exc)}
    assert "rejected" in row["original"]
    rows.append(row)
report = {"scope": "Final single-action retries of episodes ending in protocol_error. Raw text unchanged."
                   " Only frame dimensions are consumed by these parsers. No GUI, model, or rescoring.",
          "proposals": len(rows), "now_decoded": sum("kind" in row["v11"] for row in rows), "rows": rows}
(HERE / "action-schema-replay.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
print(report["proposals"], report["now_decoded"])
