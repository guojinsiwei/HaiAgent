"""Read-only progress across the original queue and the eight-worker handoff."""
import json
import os
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STALE = 120
FIELDS = ("通过", "已评", "中断", "在途", "待跑", "待核")


def read(path):
    try:
        return json.loads(path.read_bytes())
    except (FileNotFoundError, ValueError):
        return {}


def live(pid):
    if not isinstance(pid, int) or pid <= 1:
        return False
    try:
        os.kill(pid, 0)
        stat = Path("/proc") / str(pid) / "stat"
        return not stat.exists() or stat.read_text().rsplit(")", 1)[1].split()[0] not in ("Z", "X")
    except PermissionError:
        return True
    except OSError:
        return False


def queue(path, fallback, label, alerts):
    state = read(path)
    jobs = {tuple(j[:2]) for j in state.get("running", []) if isinstance(j, list) and len(j) >= 2}
    if not state:
        return set()
    age = time.time() - path.stat().st_mtime
    if jobs and (not live(state.get("pid") or fallback) or age > STALE):
        alerts.append(label + "进程已退出或心跳过期，未确认在途")
        return set()
    return jobs


def status(folder, key, task, n, active, reserved, alerts):
    paths = []
    for base in ("runs", "runs8"):
        d = folder / base / key / str(n) / "high"
        for attempt in sorted(d.glob("attempt-*")):
            if not (attempt / "reserved-for-eight.json").exists():
                paths.append(attempt)
    scores = []
    for path in paths:
        f = path / "official.json"
        if f.exists():
            row = read(f)
            if (row.get("score") not in (0, 1) or row.get("point", key) != key
                    or row.get("repeat", n) != n or row.get("task", task) != task):
                return Counter({"待核": 1})
            scores.append(int(row["score"]))
    if len(scores) > 1:
        alerts.append("{}#{} 有重复成绩".format(task, n))
        if len(set(scores)) != 1:
            return Counter({"待核": 1})
    if scores:
        return Counter({"已评": 1, "通过": scores[0]})
    if paths:
        last = paths[-1]
        if any((last / f).exists() for f in ("interruption.json", "assessment-error.json")):
            return Counter({"中断": 1})
    if (task, n) in active[1] or (not reserved and (task, n) in active[0]):
        return Counter({"在途": 1})
    return Counter({"待核" if paths else "待跑": 1})


def main():
    batches = read(HERE / "handoff8.json").get("batches")
    if not batches:
        raise SystemExit("未找到有效的 handoff8.json")
    total = Counter()
    alerts = []
    print("批次      通过   已评   中断   在途   待跑   待核")
    for label in ("swe0", "swe1", "tba"):
        batch = batches[label]
        folder = ROOT / ("eager-" + label + "-20261227")
        reserved = {tuple(j) for j in batch["reserved"]}
        active = (queue(folder / "state-eager.json", batch.get("old_pid"), label + " 旧", alerts),
                  queue(folder / "state8.json", None, label + " 新", alerts))
        tally = Counter()
        for key, task in batch["points"].items():
            for n in range(5 if label == "tba" else 10):
                tally.update(status(folder, key, task, n, active, (key, n) in reserved, alerts))
        if sum(tally[f] for f in FIELDS[1:]) != 50:
            alerts.append(label + " 名额数异常")
        if tally["待跑"] and not active[0] and not active[1]:
            alerts.append(label + " 仍有待跑名额，未确认在途")
        if any((folder / f).exists() for f in ("HOLD", "STOP", "USER-STOP", "DRAIN", "PAID_START_HOLD")):
            alerts.append(label + " 有暂停标记")
        total.update(tally)
        print(label.ljust(6) + "".join("{:7d}".format(tally[k]) for k in FIELDS))
    print("合计  " + "".join("{:7d}".format(total[k]) for k in FIELDS))
    for note in alerts:
        print("提示", note)


if __name__ == "__main__":
    main()
