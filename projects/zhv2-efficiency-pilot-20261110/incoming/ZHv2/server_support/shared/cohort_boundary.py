import json,time,os
from pathlib import Path
POLICY=Path("/data/share/lizh639/jz-live-validation-20261104/lite-osworld-solver-glm-20261107/maintenance/cohort-150-20261108/policy.json")
def guard(job,case,plan,stop=lambda:False):
 if job["task"]["split"]!="train":return
 ids=[t["task_id"] for t in plan["tasks"] if t["split"]=="train"]
 index=ids.index(job["task"]["task_id"])+1
 while index>json.loads(POLICY.read_text())["train_limit"]:
  if stop():raise RuntimeError("user_stop")
  path=Path(case)/"cohort-boundary-wait.json"
  path.write_text(json.dumps({"pid":os.getpid(),"index":index,"waiting":True,"model_requests":0,"agent_gui_actions":0,"reason":"authorized150_cohort_boundary","at":time.time()}))
  q=Path(case)/"admission-wait.json";tmp=q.with_name(q.name+".cohort.tmp");tmp.write_text(json.dumps({"pid":os.getpid(),"waiting":True,"reason":"authorized150_cohort_boundary","model_requests":0,"agent_gui_actions":0,"at":time.time()}));tmp.replace(q)
  time.sleep(1)
