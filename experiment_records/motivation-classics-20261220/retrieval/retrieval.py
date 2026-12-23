"""Offline fixed-candidate retrieval. Run with 'build' to embed or 'verify' to audit."""
import hashlib
import json
import math
import struct
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache"
TASKS = ROOT.parent / "data/tasks.json"
MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REV = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
FILES = {
    "model.onnx": "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452",
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    "sentence_bert_config.json": "fc1993fde0a95c24ec6c022539d41cf6e2f7c9721e5415d6fb6897472a9cd4b7",
    "config.json": "4be450dde3b0273bb9787637cfbd28fe04a7ba6ab9d36ac48e92b11e350ffc23",
}
DIM = 384
SIZE = 4 * DIM


def sha(data):
    return hashlib.sha256(data).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def write(name, value):
    (ROOT / name).write_bytes((json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode())


def load_tasks():
    data = json.loads(TASKS.read_bytes())
    if (len(data) != 36 or len({d["task"] for d in data}) != 36
            or sum(d["role"] == "source" for d in data) != 6
            or sum(d["role"] == "target" for d in data) != 30
            or not all(d["goal"].strip() for d in data)):
        raise ValueError("Unexpected task manifest")
    return data


def build(data):
    if any((ROOT / f).exists() for f in ("pairs.json", "vectors.f32", "metadata.json")):
        raise FileExistsError("Frozen results exist. Rebuild in a fresh directory.")
    sys.path.insert(0, str(CACHE / "deps"))
    import numpy as np
    import onnxruntime as ort
    import tokenizers
    from onnxruntime.capi import onnxruntime_pybind11_state as core

    for name, expected in FILES.items():
        if sha((CACHE / name).read_bytes()) != expected:
            raise ValueError(f"Invalid {name}")
    tok = tokenizers.Tokenizer.from_file(str(CACHE / "tokenizer.json"))
    tok.no_padding()
    tok.no_truncation()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    session = ort.InferenceSession(str(CACHE / "model.onnx"), opts, providers=["CPUExecutionProvider"])
    session.disable_fallback()
    engine = dict(provider="local in-process CPU", endpoint="onnxruntime.InferenceSession.run",
                  requested_model=MODEL, loaded_model=MODEL, revision=REV, weight_sha256=FILES["model.onnx"],
                  runtime="onnxruntime/" + ort.__version__, backend_fingerprint=sha(Path(core.__file__).read_bytes()),
                  numpy=np.__version__, tokenizers=tokenizers.__version__, python=sys.version,
                  returned_model=None, server_snapshot=None, server_fingerprint=None)
    meta = dict(experiment=ROOT.parent.name, role="retrieval", started=now(), model=engine, files=FILES,
                tasks_sha256=sha(TASKS.read_bytes()), encoder="unprefixed goal, first 254 wordpieces + CLS/SEP",
                pooling="attention-mask mean then L2", dtype="little-endian float32", dimension=DIM,
                scoring="cosine descending, then source ID ascending", requests=[])
    buf = bytearray()
    log = ROOT / ("calls-" + uuid.uuid4().hex + ".jsonl")
    meta["log"] = log.name
    with log.open("x", encoding="utf-8", newline="\n") as stream:
        for task in data:
            goal = task["goal"]
            raw = tok.encode(goal, add_special_tokens=False).ids
            ids = [tok.token_to_id("[CLS]"), *raw[:254], tok.token_to_id("[SEP]")]
            values = np.asarray([ids], dtype=np.int64)
            mask = np.ones_like(values)
            feed = {"input_ids": values, "token_type_ids": np.zeros_like(values), "attention_mask": mask}
            record = dict(physical_id=uuid.uuid4().hex, experiment=meta["experiment"], task=task["task"],
                          role="retrieval", split=task["role"], goal_sha256=sha(goal.encode()), model=engine,
                          wordpieces=len(raw), input_tokens=len(ids), truncated=len(raw) > 254,
                          input_ids_sha256=sha(values.astype("<i8").tobytes()), started=now())
            stream.write(json.dumps(dict(event="start", **record)) + "\n")
            stream.flush()
            try:
                states = session.run(None, feed)[0]
                if states.shape != (1, len(ids), DIM):
                    raise ValueError(f"Unexpected encoder shape {states.shape}")
                mean = (states * mask[..., None]).sum(1)[0] / mask.sum()
                vec = (mean / np.linalg.norm(mean)).astype("<f4")
                if not np.isfinite(vec).all():
                    raise ValueError("Non-finite embedding")
                payload = vec.tobytes()
                record.update(finished=now(), vector_sha256=sha(payload), offset=len(buf))
                buf.extend(payload)
                stream.write(json.dumps(dict(event="finish", **record)) + "\n")
                stream.flush()
                meta["requests"].append({k:v for k,v in record.items() if k != "model"})
            except BaseException as exc:
                stream.write(json.dumps(dict(event="failed", physical_id=record["physical_id"],
                                             finished=now(), error=type(exc).__name__)) + "\n")
                raise
    scores, pairs = rank(data, buf)
    meta.update(finished=now(), vectors_sha256=sha(buf), calls_sha256=sha(log.read_bytes()), rankings=scores)
    (ROOT / "vectors.f32").write_bytes(buf)
    write("metadata.json", meta)
    write("pairs.json", pairs)


def rank(data, buf):
    vectors = {d["task"]: struct.unpack_from(f"<{DIM}f", buf, i*SIZE) for i, d in enumerate(data)}
    def dot(a, b):
        return math.fsum(x*y for x,y in zip(a, b))
    norms = {key: math.sqrt(dot(v,v)) for key,v in vectors.items()}
    if not all(abs(n-1) < 1e-6 for n in norms.values()):
        raise ValueError("Expected unit vectors")
    sources = [d["task"] for d in data if d["role"] == "source"]
    rankings = {}
    for d in data:
        if d["role"] == "target":
            t = d["task"]
            row = [{"source":s, "cosine":dot(vectors[t], vectors[s])/(norms[t]*norms[s])} for s in sources]
            rankings[t] = sorted(row, key=lambda x:(-x["cosine"], x["source"]))
    return rankings, {t: row[0]["source"] for t,row in rankings.items()}


def verify(data):
    meta = json.loads((ROOT/"metadata.json").read_bytes())
    buf = (ROOT/"vectors.f32").read_bytes()
    assert len(buf) == len(data)*SIZE and sha(buf) == meta["vectors_sha256"]
    assert meta["files"] == FILES and meta["model"]["revision"] == REV
    assert meta["tasks_sha256"] == sha(TASKS.read_bytes())
    calls = (ROOT/meta["log"]).read_bytes()
    assert sha(calls) == meta["calls_sha256"]
    events = list(map(json.loads, calls.splitlines()))
    assert len(events) == 2*len(data) and len(meta["requests"]) == len(data)
    assert len({r["physical_id"] for r in meta["requests"]}) == len(data)
    for i, (d, r) in enumerate(zip(data, meta["requests"])):
        assert r["task"] == d["task"] and r["split"] == d["role"] and r["goal_sha256"] == sha(d["goal"].encode())
        assert r["offset"] == i*SIZE and r["vector_sha256"] == sha(buf[i*SIZE:(i+1)*SIZE])
        assert events[2*i]["physical_id"] == r["physical_id"] and events[2*i]["event"] == "start"
        assert events[2*i+1] == dict(event="finish", model=meta["model"], **r)
    rankings, pairs = rank(data, buf)
    assert rankings == meta["rankings"] and pairs == json.loads((ROOT/"pairs.json").read_bytes())
    print("verified", len(data), "vectors,", len(pairs), "targets,", len(set(pairs.values())), "distinct sources")
    print("pairs sha256", sha((ROOT/"pairs.json").read_bytes()))


if __name__ == "__main__":
    if sys.flags.optimize:
        raise SystemExit("Run without -O to keep verification enabled")
    tasks = load_tasks()
    if sys.argv[1:] == ["build"]:
        build(tasks)
    elif sys.argv[1:] != ["verify"]:
        raise SystemExit("Expected build or verify")
    verify(tasks)
