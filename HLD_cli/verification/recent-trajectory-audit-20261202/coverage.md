# 全量轨迹覆盖索引

所有正式尝试均保留；首次失败与重跑分别列出。Token 为已知 usage，包含缓存读取；无 usage 不推定费用为零。重复回执次数仅按完整命令和 stdout/stderr/退出码/完成状态逐字相同计算，包含合理复查，且会漏掉文件改名等语义重复。

## 21 条近期正式尝试

| 批次 / 版本 | 题目 | 官方分 | 请求 | Token | 原生证据 | 相同返回重复 | Planner 失败 |
|---|---|---:|---:|---:|---:|---:|---:|
| paired5 / 修复版 | [distribution-search](corpus/tb2-hld-v7-cli-paired5-20261202/jobs/tb2v7cli-01-hld-new-distribution-search/distribution-search__mNNfHHg/agent/live/dsh.jsonl) | 1 | 83 | 4,500,932 | 59 | 10 | 2 |
| paired5 / V7 | [distribution-search](corpus/tb2-hld-v7-cli-paired5-20261202/jobs/tb2v7cli-01-hld-old-distribution-search/distribution-search__CXzD3gr/agent/live/dsh.jsonl) | 1 | 66 | 3,907,256 | 36 | 4 | 0 |
| paired5 / 修复版 | [fix-git](corpus/tb2-hld-v7-cli-paired5-20261202/jobs/tb2v7cli-02-hld-new-fix-git/fix-git__G4TZjVo/agent/live/dsh.jsonl) | 1 | 76 | 3,786,044 | 32 | 3 | 0 |
| paired5 / V7 | [fix-git](corpus/tb2-hld-v7-cli-paired5-20261202/jobs/tb2v7cli-02-hld-old-fix-git/fix-git__W5oRK9a/agent/live/dsh.jsonl) | 1 | 60 | 3,576,189 | 35 | 6 | 0 |
| paired5 / 修复版 | [db-wal-recovery](corpus/tb2-hld-v7-cli-paired5-20261202/jobs/tb2v7cli-03-hld-new-db-wal-recovery/db-wal-recovery__RacdZPD/agent/live/dsh.jsonl) | 0 | 400 | 24,003,554 | 331 | 321 | 21 |
| paired5 / V7 | [db-wal-recovery](corpus/tb2-hld-v7-cli-paired5-20261202/jobs/tb2v7cli-03-hld-old-db-wal-recovery/db-wal-recovery__Dxpk7kn/agent/live/dsh.jsonl) | 1 | 73 | 4,402,808 | 44 | 8 | 0 |
| paired5 / 修复版 | [extract-moves-from-video](corpus/tb2-hld-v7-cli-paired5-20261202/jobs/tb2v7cli-04-hld-new-extract-moves-from-video/extract-moves-from-video__cqSXHBR/agent/live/dsh.jsonl) | 0 | 400 | 23,681,066 | 305 | 64 | 16 |
| paired5 / V7 | [extract-moves-from-video](corpus/tb2-hld-v7-cli-paired5-20261202/jobs/tb2v7cli-04-hld-old-extract-moves-from-video/extract-moves-from-video__ZzxXPr8/agent/live/dsh.jsonl) | 0 | 120 | 7,319,664 | 87 | 24 | 0 |
| paired5 / 修复版 | [gcode-to-text](corpus/tb2-hld-v7-cli-paired5-20261202/jobs/tb2v7cli-05-hld-new-gcode-to-text/gcode-to-text__NY5ucPz/agent/live/dsh.jsonl) | 0 | 52 | 2,544,371 | 39 | 0 | 2 |
| paired5 / V7 | [gcode-to-text](corpus/tb2-hld-v7-cli-paired5-20261202/jobs/tb2v7cli-05-hld-old-gcode-to-text/gcode-to-text__ZfnUhAs/agent/live/dsh.jsonl) | 0 | 400 | 27,015,156 | 278 | 99 | 17 |
| V8 extra3 / V8 | [train-fasttext](corpus/tb2-hld-v8-extra3-20261201/jobs/tb2v8e3-02-hld-old-train-fasttext/train-fasttext__i3wW6ky/agent/live/dsh.jsonl) | 0 | 1 | 0 | 0 | 0 | 0 |
| V8 extra3 / V8 | [make-doom-for-mips](corpus/tb2-hld-v8-extra3-20261201/jobs/tb2v8e3-03-hld-old-make-doom-for-mips/make-doom-for-mips__Q3vEiL9/agent/live/dsh.jsonl) | 0 | 1 | 0 | 0 | 0 | 0 |
| V8 random5-r1 / V8 | [gcode-to-text](corpus/tb2-hld-v8-random5-20261201-r1/jobs/tb2v8r5-02-hld-old-gcode-to-text/gcode-to-text__H4dNsYA/agent/live/dsh.jsonl) | 0 | 197 | 12,028,612 | 142 | 78 | 13 |
| V8 random5-r1 / V8 | [distribution-search](corpus/tb2-hld-v8-random5-20261201-r1/jobs/tb2v8r5-03-hld-old-distribution-search/distribution-search__RiqofSm/agent/live/dsh.jsonl) | 1 | 159 | 8,476,132 | 78 | 18 | 3 |
| V8 random5-r1 / V8 | [fix-git](corpus/tb2-hld-v8-random5-20261201-r1/jobs/tb2v8r5-04-hld-old-fix-git/fix-git__XGrPdSa/agent/live/dsh.jsonl) | 1 | 140 | 7,759,158 | 76 | 4 | 0 |
| V8 random5-r1 / V8 | [feal-differential-cryptanalysis](corpus/tb2-hld-v8-random5-20261201-r1/jobs/tb2v8r5-05-hld-old-feal-differential-cryptanalysis/feal-differential-cryptanalysis__ZgN3Cb5/agent/live/dsh.jsonl) | 待定 | 132 | 8,223,878 | 98 | 1 | 4 |
| V8 recovery5 / V8 | [feal-differential-cryptanalysis](corpus/tb2-hld-v8-recovery5-20261201/jobs/tb2v8rec5-01-hld-old-feal-differential-cryptanalysis/feal-differential-cryptanalysis__CP8x6Hf/agent/live/dsh.jsonl) | 待定 | 201 | 13,099,769 | 145 | 33 | 6 |
| V8 recovery5 / V8 | [db-wal-recovery](corpus/tb2-hld-v8-recovery5-20261201/jobs/tb2v8rec5-02-hld-old-db-wal-recovery/db-wal-recovery__7BWLUpX/agent/live/dsh.jsonl) | 1 | 194 | 12,589,599 | 121 | 3 | 10 |
| V8 recovery5 / V8 | [extract-moves-from-video](corpus/tb2-hld-v8-recovery5-20261201/jobs/tb2v8rec5-03-hld-old-extract-moves-from-video/extract-moves-from-video__zuGJDsM/agent/live/dsh.jsonl) | 0 | 162 | 9,660,295 | 96 | 15 | 2 |
| V8 recovery5 / V8 | [train-fasttext](corpus/tb2-hld-v8-recovery5-20261201/jobs/tb2v8rec5-04-hld-old-train-fasttext/train-fasttext__wumRLzm/agent/live/dsh.jsonl) | 0 | 41 | 2,159,303 | 29 | 0 | 0 |
| V8 recovery5 / V8 | [make-doom-for-mips](corpus/tb2-hld-v8-recovery5-20261201/jobs/tb2v8rec5-05-hld-old-make-doom-for-mips/make-doom-for-mips__A8D3RMD/agent/live/dsh.jsonl) | 0 | 178 | 18,600,652 | 175 | 52 | 6 |

## 29 条预检记录

空提交评分 0 且没有异常代表预检闭环通过，不计作算法解题失败。

| 批次 | 题目 / 试次 | 结果 |
|---|---|---|
| paired5 | [distribution-search__jpP4gyx](corpus/tb2-hld-v7-cli-paired5-20261202/preflight/preflight-tb2v7cli-01-hld-new-distribution-search/distribution-search__jpP4gyx/result.json) | 通过 |
| paired5 | [distribution-search__vN6S44B](corpus/tb2-hld-v7-cli-paired5-20261202/preflight/preflight-tb2v7cli-01-hld-old-distribution-search/distribution-search__vN6S44B/result.json) | 通过 |
| paired5 | [fix-git__8sCFD8y](corpus/tb2-hld-v7-cli-paired5-20261202/preflight/preflight-tb2v7cli-02-hld-new-fix-git/fix-git__8sCFD8y/result.json) | 通过 |
| paired5 | [fix-git__BJ62T7s](corpus/tb2-hld-v7-cli-paired5-20261202/preflight/preflight-tb2v7cli-02-hld-old-fix-git/fix-git__BJ62T7s/result.json) | 通过 |
| paired5 | [db-wal-recovery__u7Ji9C2](corpus/tb2-hld-v7-cli-paired5-20261202/preflight/preflight-tb2v7cli-03-hld-new-db-wal-recovery/db-wal-recovery__u7Ji9C2/result.json) | 通过 |
| paired5 | [db-wal-recovery__8wCLwaP](corpus/tb2-hld-v7-cli-paired5-20261202/preflight/preflight-tb2v7cli-03-hld-old-db-wal-recovery/db-wal-recovery__8wCLwaP/result.json) | 通过 |
| paired5 | [extract-moves-from-video__cdWViPW](corpus/tb2-hld-v7-cli-paired5-20261202/preflight/preflight-tb2v7cli-04-hld-new-extract-moves-from-video/extract-moves-from-video__cdWViPW/result.json) | 通过 |
| paired5 | [extract-moves-from-video__4B4b7of](corpus/tb2-hld-v7-cli-paired5-20261202/preflight/preflight-tb2v7cli-04-hld-old-extract-moves-from-video/extract-moves-from-video__4B4b7of/result.json) | 通过 |
| paired5 | [gcode-to-text__BTyGstB](corpus/tb2-hld-v7-cli-paired5-20261202/preflight/preflight-tb2v7cli-05-hld-new-gcode-to-text/gcode-to-text__BTyGstB/result.json) | 通过 |
| paired5 | [gcode-to-text__yks8cwb](corpus/tb2-hld-v7-cli-paired5-20261202/preflight/preflight-tb2v7cli-05-hld-old-gcode-to-text/gcode-to-text__yks8cwb/result.json) | 通过 |
| V8 extra3 | [extract-moves-from-video__xn6yHop](corpus/tb2-hld-v8-extra3-20261201/preflight/preflight-tb2v8e3-01-hld-old-extract-moves-from-video/extract-moves-from-video__xn6yHop/result.json) | VerifierTimeoutError: Verifier execution timed out after 1800.0 seconds |
| V8 extra3 | [train-fasttext__q6KhBKL](corpus/tb2-hld-v8-extra3-20261201/preflight/preflight-tb2v8e3-02-hld-old-train-fasttext/train-fasttext__q6KhBKL/result.json) | 通过 |
| V8 extra3 | [make-doom-for-mips__ZPZgYT9](corpus/tb2-hld-v8-extra3-20261201/preflight/preflight-tb2v8e3-03-hld-old-make-doom-for-mips/make-doom-for-mips__ZPZgYT9/result.json) | 通过 |
| V8 首批预检 | [db-wal-recovery__59mRhYg](corpus/tb2-hld-v8-random5-20261201/preflight/preflight-tb2v8r5-01-hld-old-db-wal-recovery/db-wal-recovery__59mRhYg/result.json) | VerifierInfrastructureError: Dependency archive drift |
| V8 首批预检 | [gcode-to-text__B84sq9C](corpus/tb2-hld-v8-random5-20261201/preflight/preflight-tb2v8r5-02-hld-old-gcode-to-text/gcode-to-text__B84sq9C/result.json) | VerifierInfrastructureError: Dependency archive drift |
| V8 首批预检 | [distribution-search__kmi6Log](corpus/tb2-hld-v8-random5-20261201/preflight/preflight-tb2v8r5-03-hld-old-distribution-search/distribution-search__kmi6Log/result.json) | VerifierInfrastructureError: Dependency archive drift |
| V8 首批预检 | [fix-git__xj7r9Zq](corpus/tb2-hld-v8-random5-20261201/preflight/preflight-tb2v8r5-04-hld-old-fix-git/fix-git__xj7r9Zq/result.json) | VerifierInfrastructureError: Dependency archive drift |
| V8 首批预检 | [feal-differential-cryptanalysis__nMr2aNc](corpus/tb2-hld-v8-random5-20261201/preflight/preflight-tb2v8r5-05-hld-old-feal-differential-cryptanalysis/feal-differential-cryptanalysis__nMr2aNc/result.json) | VerifierInfrastructureError: Dependency archive drift |
| V8 random5-r1 | [db-wal-recovery__BxNp7kx](corpus/tb2-hld-v8-random5-20261201-r1/preflight/preflight-tb2v8r5-01-hld-old-db-wal-recovery/db-wal-recovery__BxNp7kx/result.json) | VerifierTimeoutError: Verifier execution timed out after 900.0 seconds |
| V8 random5-r1 | [db-wal-recovery__jerCTkH](corpus/tb2-hld-v8-random5-20261201-r1/preflight/preflight-tb2v8r5-01-hld-old-db-wal-recovery-preflight-retry1/db-wal-recovery__jerCTkH/result.json) | VerifierTimeoutError: Verifier execution timed out after 900.0 seconds |
| V8 random5-r1 | [gcode-to-text__TkidJaw](corpus/tb2-hld-v8-random5-20261201-r1/preflight/preflight-tb2v8r5-02-hld-old-gcode-to-text/gcode-to-text__TkidJaw/result.json) | 通过 |
| V8 random5-r1 | [distribution-search__SwYa4ns](corpus/tb2-hld-v8-random5-20261201-r1/preflight/preflight-tb2v8r5-03-hld-old-distribution-search/distribution-search__SwYa4ns/result.json) | 通过 |
| V8 random5-r1 | [fix-git__X9wdhjc](corpus/tb2-hld-v8-random5-20261201-r1/preflight/preflight-tb2v8r5-04-hld-old-fix-git/fix-git__X9wdhjc/result.json) | 通过 |
| V8 random5-r1 | [feal-differential-cryptanalysis__7yY2Soq](corpus/tb2-hld-v8-random5-20261201-r1/preflight/preflight-tb2v8r5-05-hld-old-feal-differential-cryptanalysis/feal-differential-cryptanalysis__7yY2Soq/result.json) | 通过 |
| V8 recovery5 | [feal-differential-cryptanalysis__pehkLWF](corpus/tb2-hld-v8-recovery5-20261201/preflight/preflight-tb2v8rec5-01-hld-old-feal-differential-cryptanalysis/feal-differential-cryptanalysis__pehkLWF/result.json) | 通过 |
| V8 recovery5 | [db-wal-recovery__C6XsBRk](corpus/tb2-hld-v8-recovery5-20261201/preflight/preflight-tb2v8rec5-02-hld-old-db-wal-recovery/db-wal-recovery__C6XsBRk/result.json) | 通过 |
| V8 recovery5 | [extract-moves-from-video__6XMm7Y9](corpus/tb2-hld-v8-recovery5-20261201/preflight/preflight-tb2v8rec5-03-hld-old-extract-moves-from-video/extract-moves-from-video__6XMm7Y9/result.json) | 通过 |
| V8 recovery5 | [train-fasttext__KZMV4tx](corpus/tb2-hld-v8-recovery5-20261201/preflight/preflight-tb2v8rec5-04-hld-old-train-fasttext/train-fasttext__KZMV4tx/result.json) | 通过 |
| V8 recovery5 | [make-doom-for-mips__UUKoj24](corpus/tb2-hld-v8-recovery5-20261201/preflight/preflight-tb2v8rec5-05-hld-old-make-doom-for-mips/make-doom-for-mips__UUKoj24/result.json) | 通过 |

## 8 条历史 V7 参考

仅提供轨迹机制与历史结果参照，不与不同预算和时点的新批次混算为同配置性能对照。

| 题目 | 官方分 | 请求 | Token | 原生证据 |
|---|---:|---:|---:|---:|
| [extract-moves-from-video](corpus/tb2-hld-recuris50-20261020/jobs/tb2hr50-04-hld-extract-moves-from-video/extract-moves-from-video__Anjcwo3/agent/live/dsh.jsonl) | 0.0 | 53 | 2,848,378 | 29 |
| [feal-differential-cryptanalysis](corpus/tb2-hld-recuris50-20261020/jobs/tb2hr50-42-hld-feal-differential-cryptanalysis/feal-differential-cryptanalysis__GUrgw36/agent/live/dsh.jsonl) | 1.0 | 124 | 7,754,300 | 72 |
| [gcode-to-text](corpus/tb2-hld-recuris50-20261020/jobs/tb2hr50-45-hld-gcode-to-text/gcode-to-text__t88vsta/agent/live/dsh.jsonl) | 0.0 | 138 | 8,967,892 | 79 |
| [train-fasttext](corpus/tb2-hld-recuris50-20261020/jobs/tb2hr50-48-hld-train-fasttext/train-fasttext__hffqenr/agent/live/dsh.jsonl) | 0.0 | 82 | 5,056,161 | 60 |
| [distribution-search](corpus/tb2-hld-recuris50-20261020/jobs/tb2hr50-49-hld-distribution-search/distribution-search__fsPrcu3/agent/live/dsh.jsonl) | 1.0 | 60 | 3,571,343 | 24 |
| [db-wal-recovery](corpus/tb2-hld-recuris39-20261021/jobs/tb2hr39-12-hld-db-wal-recovery/db-wal-recovery__zHV8enT/agent/live/dsh.jsonl) | 1.0 | 113 | 6,845,299 | 41 |
| [fix-git](corpus/tb2-hld-recuris39-20261021/jobs/tb2hr39-17-hld-fix-git/fix-git__Dxm86sH/agent/live/dsh.jsonl) | 1.0 | 80 | 4,788,663 | 40 |
| [make-doom-for-mips](corpus/tb2-hld-recuris39-20261021/jobs/tb2hr39-26-hld-make-doom-for-mips/make-doom-for-mips__CZMMAbp/agent/live/dsh.jsonl) | 0.0 | 191 | 24,588,951 | 130 |

## 附加验收材料

原 paid-critic.json 六条、paid-hook.json 一条均复核，仅为小型验收探针，不计作 TB2 题目。原 offline-repair-20261202/acceptance.json 的19条验收与 suite-comparison.json 同基线34失败也已经复核。没有再次执行付费探针。
