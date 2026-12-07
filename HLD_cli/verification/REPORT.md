# HLD CLI candidate: implementation and acceptance

2026-12-02 repair: [the repaired candidate](offline-repair-20261202/REPORT.md) passes 19/19 expanded boundary checks and 28/28 targeted regression. Same-state invalid review requests are cached and repeated completion intents queue existing semantic/adviser recovery. Existing completion gaps keep the original targeted closure path. Full-task efficacy remains to be established by the fresh paired experiment.

2026-12-02 update: the expanded offline boundary acceptance **failed seven of sixteen checks**. The findings and actual-entry payload measurements are in [offline-audit-20261202/REPORT.md](offline-audit-20261202/REPORT.md). The earlier small-probe results below remain historical evidence and do not establish deployment readiness.

2026-12-01. Original HLD v7 source hash matches the paired TB2 deployment source lock. New code is in HLD_cli; historical HLD and experiment results remain frozen.

The CLI critic follows the inspected VLAA-GUI verifier design: fresh independent context, complete original task, task-category validation guidance, and uncertainty returned as missing steps. Terminal adaptation uses real execution evidence and workspace fingerprints in place of screenshots. It accepts no requirement-catalog IDs and therefore avoids the historical empty-catalog failure. The runtime rejects invented IDs, incomplete/unexecuted/unclean/failed receipts and unknown or outdated workspace fingerprints. Acceptance is still model-based public verification, never an official grade. A partial evidence window or model semantic error can still cause false acceptance/rejection; a full TB2 confusion matrix is not yet available.

The HLD turn-stopping callback calls the new critic through the original askRole/llm stream metering. Maximum output is 2048 tokens. Same-state review is cached; changed evidence or workspace causes re-review. Protocol errors and truncated responses leave a concrete solver follow-up rather than terminating the task. Budget and unknown-charge handling stay in the original HLD stream accounting.

Recuris-inspired changes: Monitor and Advisor omit duplicated historical narrative and use short current working state, while exact supplied evidence is retained for validation. The Solver's structured state display uses 8000 characters and a 2000-character recalled-memory budget rather than 24000/8000. Full task/evidence persists and is retrievable through kz_history. The semantic planner/exploration and original DSH history-compaction mechanism remain active. Character display reduction alone does not establish token savings.

Offline: six real local Python check probes with deterministic protocol doubles, six new critic/hook/state tests, and original native-execution/evidence regression (27 total) passed. The six probe results test mechanics; their scripted model doubles do not measure semantic judgment.

Paid semantic probes: six independent deepseek-flash requests; one correct saved artifact accepted; wrong value, absent file, insufficient speedup, incomplete coverage and stale proof rejected. All 6 matched expectations, 2809 known tokens, no unknown usage. Exact provider replies and inputs are in paid-critic.json. These are synthetic public checks, not benchmark tasks.

Paid HLD hook: actual saved result.json inspected by a real Python assertion, then accepted through the actual HLD completion hook and shared request ledger; second identical review used the cache with no extra model request. Provider usage and response are in paid-hook.json. Other shell execution and host permissions use the existing DSH path, covered by targeted native regression.

Broad historical suite differential: baseline 334 pass/36 fail; candidate 340 pass/36 fail, with identical failure names (suite-comparison.json). Inherited failures mean the broad suite is not green. This candidate has not been deployed for full TB2 problem-solving trials. No success-rate or total-token improvement is claimed.
