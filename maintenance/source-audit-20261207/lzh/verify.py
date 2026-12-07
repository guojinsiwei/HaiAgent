from pathlib import Path
import hashlib,json,sys
root=Path(__file__).resolve().parents[3]
manifest=json.loads(Path(__file__).with_name("manifest.json").read_text(encoding="utf-8"))
errors=[]
for row in manifest["files"]:
 p=root/row["path"]
 if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=row["sha256"]:errors.append(row["path"])
print(json.dumps({"checked":len(manifest["files"]),"errors":errors},ensure_ascii=False))
sys.exit(bool(errors))
