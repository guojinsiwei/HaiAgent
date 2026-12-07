# CubeStudio benchmark scouting, 2026-11-07

Both existing SSH aliases are reachable: cubestudio_container (lizh639-aa91) and cubestudio_container2 (lizh639-8e64). Each container has an actual cgroup limit of 10 CPUs and 16,000,000,000 bytes; the host-level 192 CPUs and roughly 500GiB memory are not its allocation. The two containers share /mnt/lizh639. Neither has a docker executable. Do not restore old gui-web-formal-20261101 workers or its user-stop marker.

Used each host's existing Playwright installation via /mnt/lizh639/gui-web-formal-20261101/venv311/bin/python and cached browsers. Independent outputs live under /mnt/lizh639/jz-benchmark-scout-20261107, separated by role. Both hosts passed a three-context local browser form/submit/screenshot smoke in about 1.1 seconds, CPU-only, zero model API calls and zero benchmark episodes. This measures a local fixture only, not full episode speed or benchmark success.

Cube 1: cube1-webarena-lite downloaded and audited 165 official distinct tasks. Current dataset URL: https://raw.githubusercontent.com/THUDM/VisualAgentBench/main/VAB-WebArena-Lite/new/test_webarena_lite.raw.json . The README's older config_files/wa path returned 404. Official tasks include shopping, admin, map, Reddit, GitLab and cross-site tasks.

Cube 2: cube2-visualwebarena audited all three official task files: classifieds234, Reddit210, shopping466; total910. Existing official browser_env/evaluation_harness code is available in the old shared upstream/visualwebarena directory, but task data were absent and have now been fetched into this new scouting directory.

Recommendation: use both CubeStudio hosts for the SAME WebArena-Lite six-arm cohort, initially three browser workers per host; consider VisualWebArena next for image-grounded tasks. BrowserGym offers shared official adapters for WebArena Verified and VisualWebArena, with instance reset options. WorkArena++ is relevant for planning and memory but needs separately approved ServiceNow instance access, making immediate setup less direct.

Not yet complete: provision/reset isolated website backends, bind the current JZ screenshot/action interface to the chosen official adapter and official evaluator, freeze train/dev/validation/heldout partitions by template, and approve a separate paid benchmark budget. Existing OSWorld GLM1000-CNY authorization is scoped to that experiment and has not been spent on these jobs. Old website state has not been reset or altered, no private source uploaded to new destinations, no GPU used, no paid model experiments started. The two finite zero-API scouting jobs have completed; do not report them as running full benchmark experiments.

Official references: https://github.com/THUDM/VisualAgentBench/tree/main/VAB-WebArena-Lite ; https://github.com/web-arena-x/visualwebarena ; https://github.com/ServiceNow/BrowserGym ; https://github.com/ServiceNow/WorkArena .
