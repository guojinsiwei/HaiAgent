"""Transfer only untouched WebGames keys while existing surf3 dispatchers are live."""
import fcntl
import json
from pathlib import Path

root = Path(__file__).resolve().parent
with (root / "wz7-transfer.lock").open("a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    receipt = root / "wz7-web-transfer.json"
    if receipt.exists():
        print(len(json.loads(receipt.read_text())))
        raise SystemExit()
    tasks = json.loads((root / "surf3.json").read_text())["tasks"]
    web = [row for row in tasks if row[1] == "webgames"]
    groups = sorted({(f,m) for f,_,m,_ in web})
    owned = []
    for f,m in groups:
        keys = [r for r in web if (r[0],r[2]) == (f,m)]
        selected = []
        for row in reversed(keys):
            _,_,_,tid = row
            slug = tid.replace("/*","-all")
            claim = root/"claims"/("-".join((f,"webgames",m,slug)))
            case = root/"runs"/f/"webgames"/m/slug
            marker = case/"assigned-to-WZ7.json"
            if marker.exists():
                selected.append(row)
            elif not claim.exists():
                try:
                    case.mkdir(parents=True,exist_ok=False)
                except FileExistsError:
                    continue
                marker.write_text(json.dumps(row))
                selected.append(row)
            if len(selected)>=34:
                break
        owned.append(selected)
    rows=[group[i] for i in range(max(map(len,owned))) for group in owned if i<len(group)]
    tmp=receipt.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows))
    tmp.replace(receipt)
    print(len(rows))
