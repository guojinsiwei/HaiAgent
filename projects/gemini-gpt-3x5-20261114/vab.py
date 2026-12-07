"""Independent VAB evaluator using the installed native site, browser and grader."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import socket
import sys
import time

ROOT = Path(__file__).resolve().parent
school = socket.gethostname().upper() == "WZ7"
base = Path("/mnt/data3/surf3/osworld-migration-20261112/vab-shard-20261114")
bench = (Path("/data/share/lizh639") if school else base/"school-root")/"vab-webarena-lite-20261112"
sys.path.insert(0,str(bench))
family, method, tid = sys.argv[1:]
coordinate_retry = os.environ.get("GEMINI_VAB_ATTEMPT", "")
if coordinate_retry and (family != "gemini" or coordinate_retry != "coordinates-001"):
    raise ValueError("Invalid coordinate recovery attempt")
run_root = ROOT/(coordinate_retry or "runs")
host = "wz7" if school else "surf3"
assert [family,"vab",method,tid] in json.loads((ROOT/(host+".json")).read_text())["tasks"]
import vab_episode
task = vab_episode.dataset(bench)[int(tid)]
site, = task["sites"]
native_cms = school and site=="shopping_admin" and (ROOT/"native-cms.enabled").exists()
if native_cms and int(tid)>=100 and Path.cwd()!=ROOT:
    raise SystemExit("Assigned to the WZ7 native CMS dispatcher")
if native_cms:
    import fcntl
    episode_lock = (ROOT/"native-claims"/f"{family}-vab-{method}-{tid}.lock").open("a")
    try:
        fcntl.flock(episode_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Episode already active")
    target=run_root/family/"vab"/method/tid
    network_retry=(target/"retry-network-once.json").is_file()
    if network_retry and (Path.cwd()!=ROOT or list(target.iterdir())!=[target/"retry-network-once.json"]):
        raise SystemExit("Network recovery already started or owned by native dispatch")
    if target.exists() and not network_retry:
        raise SystemExit("Episode already started")
    from cms_network import admit
    host_slot = admit(ROOT)
if school:
    import vab_launch as native
    assert site in ("shopping_admin","map")
    if site=="map":
        native.SITE_RECEIPTS["map"]="receipts/cube-map-20261114/map-verified.json"
elif site=="reddit":
    sys.path.insert(0,str(base))
    import surf_dispatch
    native,vab_episode,_=surf_dispatch.import_vab()
    surf_dispatch.require_surf()
    surf_dispatch.verify_runner(native)
    native.RUNTIME=bench.parent/"frozen-baselines-20261109/releases/v3/runtime"
    surf_dispatch.configure_vab(native,vab_episode)
else:
    sys.path.insert(0,str(base/"original-site-expansion-20261114"))
    from expansion_methods import configure
    native, vab_episode = configure(site)
candidate=method in ("adas","aflow")
proof, _, missing = native.capabilities(bench, method_id="agent-s3" if candidate else method, site_id=site,
                                        require_integration=not (school and site=="map"))
if missing:
    raise RuntimeError(str(missing))
if school and site=="shopping_admin":
    recovered=bench/"receipts/wz7-cms-db-recovery-20261114"
    revised=json.loads((recovered/"site.json").read_text())
    integrated=json.loads((recovered/"integrated-preflight.json").read_text())
    assert integrated["passed"] and integrated["site_cleanup"] and integrated["source_snapshot"]==proof["image_id"]==revised["image_id"]
    assert native.digest(Path(revised["launcher_file"]))==revised["launcher_sha256"]
    proof=revised
    from cms_network import configure as configure_network
    load_original_site = native.load_site
    native.load_site = lambda verified: configure_network(load_original_site(verified))
vab_episode.mapped_task(task, site, "http://127.0.0.1")
if school:
    import fcntl
    while True:
        fs=os.statvfs(bench)
        free=fs.f_bavail*fs.f_frsize
        # Map opens a browser against the existing read-only backend. CMS clones a database.
        memory_field="MemAvailable:" if site=="map" or native_cms else "MemFree:"
        mem=int(next(s.split()[1] for s in Path("/proc/meminfo").read_text().splitlines() if s.startswith(memory_field)))
        io=float(Path("/proc/pressure/io").read_text().splitlines()[0].split("avg10=")[1].split()[0])
        if free>=120*1024**3 and mem>=108*1024**2 and io<15:
            break
        if (ROOT/"STOP").exists():
            raise SystemExit("Stopped before site initialization")
        time.sleep(15)
out = run_root/family/"vab"/method/tid
out.mkdir(parents=True,exist_ok=native_cms and network_retry)
if native_cms and network_retry:
    (out/"retry-network-started").touch(exist_ok=False)
record = dict(task_id=int(tid), method=method, family=family, site=site, phase="setup", official_score=None)
start = time.monotonic()
from vab_transport import EpisodeResourceStop
from contextlib import redirect_stdout
wire = sys.stdout


class Client:
    count = 0
    def check_deadline(self):
        if time.monotonic()-start>7200:
            raise TimeoutError("Episode time limit")
    def complete(self, role, payload):
        self.check_deadline()
        self.count += 1
        if self.count>150:
            raise RuntimeError("Episode request limit")
        if school:
            print(json.dumps(dict(role=role,payload=payload,coordinate_attempt=coordinate_retry)),file=wire,flush=True)
            response=json.loads(sys.stdin.readline())
            if "value" not in response:
                raise RuntimeError(response.get("error","Meter disconnected"))
            model_event(role)
            return response["value"]
        from relay import complete
        if family == "gemini" and (candidate or role == "solver"):
            from gemini_coordinates import visual_call
            return visual_call(lambda name, body: complete(family,name,body,out/"requests"),
                               role,payload,out/"coordinate-map.jsonl")
        return complete(family,role,payload,out/"requests")
    def close(self):
        pass
    def summary(self):
        return {"requests":self.count}


def model_event(role):
    with (out/"model-events.jsonl").open("a") as log:
        print(json.dumps({"at":time.time(),"role":role}),file=log)


def run():
    if school:
        if os.statvfs(bench).f_bavail*os.statvfs(bench).f_frsize<100*1024**3:
            raise RuntimeError("Insufficient school disk headroom")
    else:
        import surf_dispatch
        if surf_dispatch.enough_host_resources()<1:
            raise RuntimeError("Insufficient surf3 headroom")
    execute = vab_episode.native_episode
    if site == "shopping":
        import shopping_browser_cleanup
        execute = shopping_browser_cleanup.wrap_episode(vab_episode,execute)
    with ExitStack() as stack:
        evidence=bench/"receipts"/ROOT.name/family/method/tid
        if coordinate_retry:
            evidence=evidence/coordinate_retry
        if native_cms and network_retry:
            evidence=evidence/"network-repair-001"
        evidence.mkdir(parents=True,exist_ok=False)
        record["lease_evidence"]=str(evidence)
        if school and site=="map":
            capacity=json.loads((ROOT/"map-capacity.json").read_text())
            backend=json.loads((bench/"receipts/cube-map-20261114/backend.json").read_text())
            assert capacity["backend"]==backend and capacity["source_image"]==proof["image_id"] and capacity["cleanup"]
            lease=stack.enter_context(native.load_site(proof).open_site(evidence))
            assert lease["site"]==site and lease["image_id"]==proof["image_id"]
        elif native_cms:
            # Stagger the costly DB initialization, then retain the private lease
            # while the next browser is initialized in a different container.
            import fcntl
            while True:
                io_pressure=float(Path("/proc/pressure/io").read_text().splitlines()[0].split("avg10=")[1].split()[0])
                cold_slots=6 if io_pressure<15 else 3
                for i in range(cold_slots):
                    cold=(ROOT/f"cms-native-cold-{i}.lock").open("a")
                    try:
                        fcntl.flock(cold,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    except BlockingIOError:
                        cold.close()
                        continue
                    break
                else:
                    time.sleep(2)
                    continue
                break
            with cold:
                lease=stack.enter_context(native.load_site(proof).open_site(evidence))
                assert lease["site"]==site and lease["image_id"]==proof["image_id"]
        else:
            lease=native.lease_site(bench,proof,evidence,stack)
        def make_method(call):
            if candidate:
                if school:
                    import base64
                    class RemoteCandidate:
                        def predict(self,instruction,png):
                            print(json.dumps({"candidate":method,"instruction":instruction,"png":base64.b64encode(png).decode(),"coordinate_attempt":coordinate_retry}),file=wire,flush=True)
                            reply=json.loads(sys.stdin.readline())
                            if "action" not in reply:
                                raise RuntimeError(reply.get("error","Candidate disconnected"))
                            if reply.get("model_responded"):
                                model_event(method)
                            return reply["action"]
                    return RemoteCandidate()
                from web_candidate import WebCandidate
                agent=WebCandidate(method,call)
                stack.callback(agent.close)
                return agent
            if school and method in ("agent-s3", "vlaa-gui"):
                import fcntl
                shard = bench / "receipts/cube-map-20261114"
                route = json.loads((shard / "routes.json").read_text())[method]
                for slot in range(route["max_workers"]):
                    ticket = (ROOT / f"cube-{method}-{slot}.lock").open("a")
                    try:
                        fcntl.flock(ticket, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        ticket.close()
                        continue
                    stack.enter_context(ticket)
                    sys.path.insert(0, str(shard))
                    from cube_method_proxy import CubeMethod
                    agent = CubeMethod(call, method, out, route)
                    stack.callback(agent.close)
                    record["method_host"] = json.loads((out / "cube-method-identity.json").read_text())["host"]
                    record["model_accounting"] = "3x5 original episode meter"
                    return agent
            return native.episode_method(call,method,out,stack)
        execute(bench,out,task,lease,make_method,
                Client,EpisodeResourceStop,record)
    record["site_cleanup"]=True


with redirect_stdout(sys.stderr):
    try:
        run()
    except Exception as error:
        record.update(error=str(error)[:500],phase="engineering_failure")
    finally:
        vab_episode.write_json(out/"result.json",record)
