"""Five fresh TB2.1 tasks. Keep the original solver isolation and verifier."""
import hashlib
import json
from pathlib import Path
from types import ModuleType

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[1] / "delta-five-20261217" / "term"
ADAPTER_SHA = "089e2fc91239f959ecb1ee73ff49156d5730f1f0cb16e74ee21d731437938d53"
DATASET_SHA = "d90b4389992d07ed6f4ab8de963a70241eaa4b60072eeaec4c3b261b6c4a6dd8"
IMAGES = {
    "gcode-to-text": "174ac52b2c4ae7e2bad19ae1f5e61ee91b1344c8ab1bf57bed5333c15249a402",
    "polyglot-rust-c": "42e1c101034156ab6a0cbefc63ee654ab7fccb668e1580a090abba89244f6a93",
    "polyglot-c-py": "e1956576c394084e01441646e27f54bf0a246d83b764d9d14b04273e00302f07",
    "write-compressor": "795a10ee52aa610a840b6587c5a1d2194175faa76c58879c8846a115b601902a",
    "path-tracing": "189b026301d200f7d2dec5cc9dc617c3c70163e687b407201a6a9300fdf8d655",
}


def checked(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Changed TB2.1 input {path}")
    return data


# Private copy in memory. The shared LongCLI/TB adapter keeps its original globals.
checked(OLD / "tb21/dataset.toml", DATASET_SHA)
_tb = ModuleType("_tb21_five")
_tb.__file__ = str(OLD / "adapter_term.py")
exec(compile(checked(Path(_tb.__file__), ADAPTER_SHA), _tb.__file__, "exec"), vars(_tb))
_tb.TERMS = tuple(IMAGES)
_tb.TB_IDS = IMAGES
_old_row = _tb._row
_bind = _tb.bind
WHEELS = HERE / "wheels"


def _row(domain, task):
    _tb.require(domain == "tb21" and task in IMAGES, "task outside the new TB2.1 sample")
    row = _old_row(domain, task)
    row["wheels_sha"] = _tb.tree(WHEELS)
    row["verifier_python_sha"] = _tb.tree(OLD / "py313")
    return row


def _verifier_bind(src, dst, read_only=True):
    if dst == "/wheels":
        _tb.require(read_only and src == OLD / "wheelhouse/313", "unexpected verifier mount")
        # Same offline Python 3.13 as the original regex-log grader. This mount is
        # only reached by _grade, never by _prepare or invoke(solve, ...).
        return (_bind(WHEELS, dst) + _bind(OLD / "py313", "/usr/local")
                + ["-e", "LD_LIBRARY_PATH=/usr/local/lib:/usr/local/aux"])
    return _bind(src, dst, read_only)


_tb._row = _row
_tb.bind = _verifier_bind


def catalog(benchmark="tb21"):
    _tb.require(benchmark == "tb21", "TB2.1 only")
    rows = _tb.catalog(benchmark)
    pinned = HERE / "rows.json"
    if pinned.exists():
        _tb.require(rows == json.loads(pinned.read_bytes()), "TB2.1 catalog drift")
    return rows


def evaluate(row, job, audit, scratch, solve):
    _tb.require(job["benchmark"] == "tb21", "mismatched benchmark")
    return _tb.evaluate(row, job, audit, scratch, solve)
