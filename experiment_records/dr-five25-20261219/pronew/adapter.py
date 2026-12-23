"""The Dec 17 grading code in an isolated package, with a five-task catalog."""
from .adapter_pro import HERE, base, ensure, evaluate, one


def catalog(benchmark="swepro"):
    ensure(benchmark in (None, "swepro"), "expected SWE-bench Pro V2")
    release = base.read(HERE / "release.json")
    for file, digest in release["harness"].items():
        ensure(base.sha(HERE / file) == digest, "harness changed " + file)
    tasks = base.read(HERE / "pro-files.json")
    ensure(len(tasks) == 5 and tasks.keys().isdisjoint(release["excluded"]),
           "sample size or exclusion failure")
    return [one("swepro", t) for t in tasks]
