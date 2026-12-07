"""Verify simultaneous WZ7 Map browser sessions against the native scorer."""
from pathlib import Path
import concurrent.futures
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

root = Path(__file__).resolve().parent
bench = root.parent / "vab-webarena-lite-20261112"
original = bench / "receipts/cube-map-20261114"
sys.path[:0] = [str(original), str(bench)]
import map_site
from vab_episode import browser_setup, capture, close_browser, dataset, mapped_task

capacity = 26


def session(directory, index):
    job = directory / str(index)
    job.mkdir()
    with map_site.open_site(job) as lease:
        url = lease["base_url"]
        task = mapped_task(dataset(bench)[90], "map", url)
        with browser_setup(bench, url, "map"):
            from browser_env.envs import ScriptBrowserEnv
            from browser_env import actions
            from evaluation_harness.evaluators import evaluator_router
            cfg = job / "task.json"
            cfg.write_text(json.dumps(task))
            env = ScriptBrowserEnv(observation_type="image", current_viewport_only=True,
                                   viewport_size={"width": 1280, "height": 720})
            try:
                obs, info = env.reset(seed=0, options={"config_file": str(cfg)})
                capture(obs, job, 0)
                grader = evaluator_router(cfg)
                trajectory = [{"observation": obs, "info": info}, actions.create_stop_action("")]
                def score():
                    return grader(trajectory=trajectory, config_file=cfg, page=env.page)
                assert score() == 0
                env.page.goto(task["eval"]["reference_url"], wait_until="domcontentloaded")
                assert score() == 1
                (job / "ready").touch()
                end = time.monotonic() + 180
                while len(list(directory.glob("*/ready"))) < capacity:
                    if time.monotonic() > end:
                        raise TimeoutError("Concurrent Map session barrier")
                    time.sleep(.3)
            finally:
                assert close_browser(env)
    assert json.loads((job / "map-cleanup.json").read_text())["cleanup_verified"]


def verify():
    lock = (root / "map-capacity.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    backend = json.loads((original / "backend.json").read_text())
    url = "http://127.0.0.1:" + str(backend["port"])
    end = time.monotonic() + 900
    while True:
        try:
            def get(path):
                with urllib.request.urlopen(url + path, timeout=15) as response:
                    return response.read()
            assert get("/tile/0/0/0.png").startswith(bytes.fromhex("89504e47"))
            assert json.loads(get("/nominatim/search?q=Carnegie+Music+Hall&format=jsonv2"))
            assert json.loads(get("/osrm/routed-car/route/v1/driving/-79.948,40.444;-79.943,40.443"))["code"] == "Ok"
            break
        except Exception as exc:
            print("waiting for backend", str(exc)[:150], flush=True)
            if time.monotonic() >= end:
                raise
            time.sleep(8)
    evidence = Path(tempfile.mkdtemp(prefix="map-capacity-", dir=root))
    with concurrent.futures.ThreadPoolExecutor(capacity) as pool:
        futures = []
        for i in range(capacity):
            futures.append(pool.submit(subprocess.run,
                [sys.executable, "-Bu", __file__, str(evidence), str(i)],
                stdin=subprocess.DEVNULL, check=True, timeout=360))
            time.sleep(.3)
        for future in futures:
            future.result()
    result = dict(at=time.time(), verified_concurrency=capacity, backend=backend,
                  source_image=map_site.IMAGE, native_scores=[0, 1], cleanup=True, evidence=str(evidence))
    tmp = root / "map-capacity.tmp"
    tmp.write_text(json.dumps(result))
    tmp.replace(root / "map-capacity.json")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        verify()
    else:
        session(Path(sys.argv[1]), int(sys.argv[2]))
