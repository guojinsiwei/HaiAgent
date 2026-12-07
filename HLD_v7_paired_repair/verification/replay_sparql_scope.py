"""Run the recorded submissions on independently constructed examples of the public conditions."""
import argparse
import hashlib
import json
from pathlib import Path

import rdflib
from rdflib import Graph, Literal, Namespace, RDF, XSD


def example_graph():
    uni = Namespace("http://university.org/ontology/")
    graph = Graph()
    placements = {
        "Separate": [("GR", 1), ("US", 11)],  # EU and size in different departments
        "Pooled": [("GR", 6), ("GR", 6)],  # only their sum exceeds ten
        "Together": [("GR", 11)],  # both in one department
        "NoEU": [("US", 11)],
    }
    for name, departments in placements.items():
        person = uni[name]
        graph.add((person, RDF.type, uni.Person))
        graph.add((person, uni.hasName, Literal(name)))
        graph.add((person, uni.role, Literal("Professor")))
        for index, (country, count) in enumerate(departments):
            dep = uni[f"{name}Department{index}"]
            course = uni[f"{name}Course{index}"]
            college = uni[f"{name}University{index}"]
            graph.add((person, uni.worksIn, dep))
            graph.add((dep, uni.belongsTo, college))
            graph.add((college, uni.locatedInCountry, Literal(country)))
            graph.add((course, uni.isTaughtIn, dep))
            for number in range(count):
                student = uni[f"{name}Student{index}_{number}"]
                graph.add((student, uni.isEnrolledIn, course))
                graph.add((student, uni.hasEnrollmentDate, Literal("2025-01-01", datatype=XSD.date)))
    return graph


def submitted_query(jobs, arm, receipt):
    files = (jobs / f"tb2-iteration-hld-{arm}-sparql-university").glob("**/kz/*.jsonl")
    for path in files:
        for raw in path.read_text(encoding="utf-8").splitlines():
            event = json.loads(raw)
            row = event.get("evidence", {})
            if event.get("event") == "outcome" and row.get("id") == receipt:
                assert row["tool"] == "write"
                args = json.loads(row["command"].split(" ", 1)[1])
                assert args["file_path"] == "/app/solution.sparql"
                return args["content"]
    raise ValueError(f"missing recorded query {arm}/{receipt}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jobs", type=Path, help="Extracted experiment jobs directory")
    args = parser.parse_args()
    graph = example_graph()
    expected = {"Separate", "Together"}
    rows = []
    for arm, receipt, regression in [
        ("new", "E19", {"Separate", "Together", "Pooled"}),
        ("new", "E29", {"Together", "Pooled"}),
        ("old", "E25", expected),
    ]:
        query = submitted_query(args.jobs, arm, receipt)
        actual = {str(row[0]) for row in graph.query(query)}
        if actual != regression:
            raise AssertionError(f"{arm}/{receipt}: unexpected replay result {actual}")
        rows.append({"arm": arm, "receipt": receipt, "query_sha256": hashlib.sha256(query.encode()).hexdigest(),
                     "selected": sorted(actual), "missing": sorted(expected-actual), "extra": sorted(actual-expected)})
    print(json.dumps({"rdflib": rdflib.__version__, "expected": sorted(expected), "replays": rows}, indent=2))


if __name__ == "__main__":
    main()
