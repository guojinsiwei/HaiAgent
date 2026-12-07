"""Exercise the three archived E60 assertions against two small in-memory tables."""
import ast
import json
from pathlib import Path
import shlex

import pandas as pd


def compare(edges):
    d = pd.DataFrame(edges, columns=["from", "to"])[["to", "from"]]
    # These expressions are checked against the archived checker below.
    registered = (list(d.columns) == ["to", "from"], len(d) == 6, not (d["to"] == "U").any())
    return {"registered_checks_pass": all(registered), "distinct_edges": len(d.drop_duplicates())}


def main():
    fixture = Path(__file__).with_name("fixtures") / "goal-proofs.json"
    archived = json.loads(fixture.read_text(encoding="utf-8"))["bn-fit-modify"]
    command = archived["rows"]["E60"]["arguments"]["command"]
    argv = shlex.split(command)
    assert argv[:5] == ["cd", "/app", "&&", "python3", "-c"]
    predicates = [ast.dump(stmt.test) for stmt in ast.parse(argv[5]).body if isinstance(stmt, ast.Assert)]
    expected = ['list(d.columns) == ["to", "from"]', "len(d) == 6", 'not (d["to"] == "U").any()']
    assert predicates == [ast.dump(ast.parse(expr, mode="eval").body) for expr in expected]
    duplicate = compare([("U", "A")] * 6)
    distinct = compare([("U", n) for n in "ABCDEF"])
    assert duplicate == {"registered_checks_pass": True, "distinct_edges": 1}
    assert distinct == {"registered_checks_pass": True, "distinct_edges": 6}
    print(json.dumps({"receipt": "E60", "pandas": pd.__version__, "duplicate": duplicate, "distinct": distinct}))


if __name__ == "__main__":
    main()
