"""Persistent study protocol and one-shot final evaluation admission.

This is a trusted local ledger, not a sandbox or a proof of human non-exposure.
Hosts must reuse the same study directory and supply truthful historical contact
records. Task contents and final trajectories never belong in the protocol.
"""
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
from uuid import uuid4

from .schema import canonical


SPLITS = ("search_train", "search_selection", "development", "confirmation", "test")


def _hash(value):
    return sha256(canonical(value).encode("utf-8")).hexdigest()


def _identity(value):
    if (type(value) is not str or len(value) != 64
            or any(c not in "0123456789abcdef" for c in value)):
        raise ValueError("Expected a SHA256 identity")


def _keys(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError("Unexpected or missing protocol fields: " + repr(keys))


def _strings(values):
    if (not isinstance(values, list) or any(type(t) is not str or not t.strip() for t in values)
            or len(values) != len(set(values))):
        raise ValueError("Expected unique nonempty strings")


def _validate(protocol, history):
    from .learning import Gate
    _keys(protocol, ("dataset", "splits", "groups", "settings", "analysis", "test_status", "audit_evidence"))
    if type(protocol["dataset"]) is not str or not protocol["dataset"].strip():
        raise ValueError("A stable dataset identity is required")
    _keys(protocol["splits"], SPLITS)
    groups, seen_ids, seen_groups = protocol["groups"], set(), set()
    if not isinstance(groups, dict):
        raise ValueError("Task family metadata is required")
    for split in SPLITS:
        ids = protocol["splits"][split]
        _strings(ids)
        if not ids or any(type(groups.get(t)) is not str or not groups[t].strip() for t in ids):
            raise ValueError("Every split requires tasks and family identities")
        families = {groups[t] for t in ids}
        if seen_ids.intersection(ids) or seen_groups.intersection(families):
            raise ValueError("Task or family leakage across study splits")
        seen_ids.update(ids)
        seen_groups.update(families)
    if set(groups) != seen_ids:
        raise ValueError("Family metadata must cover exactly the study tasks")
    settings = protocol["settings"]
    _keys(settings, ("gate", "max_search_evaluations", "max_proposals", "minibatch_size", "seed",
                     "config_sha256", "source_sha256", "training_manifest_sha256", "test_manifest_sha256",
                     *(("require_full_coverage",) if "require_full_coverage" in settings else ())))
    if type(settings.get("require_full_coverage", False)) is not bool:
        raise ValueError("Coverage requirement must be boolean")
    gate = Gate(**settings["gate"])
    if asdict(gate) != settings["gate"]:
        raise ValueError("Gate defaults must be explicitly frozen")
    for key in ("max_search_evaluations", "max_proposals", "minibatch_size"):
        if type(settings[key]) is not int or settings[key] < 1:
            raise ValueError("Search limits must be positive integers")
    if type(settings["seed"]) is not int:
        raise ValueError("Seed must be an integer")
    if settings["minibatch_size"] > len(protocol["splits"]["search_train"]):
        raise ValueError("Minibatch exceeds training split")
    if any(len(protocol["splits"][s]) < gate.min_cases for s in ("development", "confirmation")):
        raise ValueError("Release splits do not satisfy the frozen gate")
    _identity(settings["config_sha256"])
    _identity(settings["source_sha256"])
    _identity(settings["training_manifest_sha256"])
    _identity(settings["test_manifest_sha256"])
    analysis = protocol["analysis"]
    _keys(analysis, ("primary", "invalid", "bootstrap_seed", "bootstrap_samples"))
    if (analysis["primary"] != "paired_success_rate"
            or analysis["invalid"] != "report_unresolved_no_retry"
            or type(analysis["bootstrap_seed"]) is not int
            or type(analysis["bootstrap_samples"]) is not int or analysis["bootstrap_samples"] < 2):
        raise ValueError("Unsupported or incomplete analysis plan")
    if (protocol["test_status"] not in {"unverified", "audited_unseen", "regression"}
            or type(protocol["audit_evidence"]) is not str):
        raise ValueError("Explicit test provenance is required")
    if protocol["test_status"] == "audited_unseen" and not protocol["audit_evidence"].strip():
        raise ValueError("Unseen status requires an audit evidence reference")
    _keys(history, ("exposed_ids", "exposed_groups", "source_evidence"))
    for values in history.values():
        _strings(values)
    touched = (set(protocol["splits"]["test"]) & set(history["exposed_ids"])
               or {groups[t] for t in protocol["splits"]["test"]} & set(history["exposed_groups"]))
    if touched and protocol["test_status"] != "regression":
        raise ValueError("Historically exposed test tasks or families require regression status")


class Study:
    """One immutable search/selection protocol and one final paired evaluation.

    Claims are durable before effects. A missing receipt consumes its claim and
    blocks automatic replay. Selecting a new output directory cannot restart a
    study; callers must not create a new ledger to erase its contact history.
    """

    def __init__(self, root):
        self.root = Path(root).resolve()
        self._load()  # Fail before the first model call if storage is incomplete.

    @staticmethod
    def validate(protocol, *, history):
        """Validate metadata without creating storage or reading task contents."""
        _validate(json.loads(canonical(protocol)), json.loads(canonical(history)))

    @classmethod
    def create(cls, root, protocol, *, history):
        protocol, history = json.loads(canonical(protocol)), json.loads(canonical(history))
        _validate(protocol, history)
        root = Path(root).resolve()
        root.mkdir(parents=True, exist_ok=False)
        manifest = dict(protocol=protocol, history=history)
        with (root / "protocol.json").open("x", encoding="utf-8") as stream:
            stream.write(canonical(manifest))
            stream.flush()
            os.fsync(stream.fileno())
        state = dict(protocol_sha256=_hash(manifest), phase="prepared", baseline_id=None,
                     candidate_id=None, hypothesis=None, final_id=None, proposals=0,
                     claims=[], exposures=[], learning_result=None, test_report=None)
        cls._write(root / "state.json", state)
        return cls(root)

    @staticmethod
    def _write(path, value):
        temp = path.with_name(path.name + "." + uuid4().hex + ".tmp")
        with temp.open("x", encoding="utf-8") as stream:
            stream.write(canonical(value))
            stream.flush()
            os.fsync(stream.fileno())
        temp.replace(path)

    def _load(self):
        manifest = json.loads((self.root / "protocol.json").read_text(encoding="utf-8"))
        _keys(manifest, ("protocol", "history"))
        _validate(manifest["protocol"], manifest["history"])
        state = json.loads((self.root / "state.json").read_text(encoding="utf-8"))
        if state["protocol_sha256"] != _hash(manifest):
            raise ValueError("Frozen study protocol has changed")
        return manifest, state

    @contextmanager
    def _transaction(self):
        path = self.root / "study.lock"
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise RuntimeError("Study lock exists; inspect owner before recovery") from None
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(str(os.getpid()))
            manifest, state = self._load()
            yield manifest["protocol"], state
            self._write(self.root / "state.json", state)
        finally:
            path.unlink()

    @property
    def protocol(self):
        return self._load()[0]["protocol"]

    @property
    def identity(self):
        return self._load()[1]["protocol_sha256"]

    def snapshot(self):
        return self._load()[1]

    @property
    def test_status(self):
        manifest, state = self._load()
        return self._test_status(manifest["protocol"], state)

    @staticmethod
    def _test_status(protocol, state):
        audit = state.get("provenance_audit")
        return audit["status"] if audit is not None else protocol["test_status"]

    def resolve_test_provenance(self, status, evidence, *, exposed_ids=(), exposed_groups=()):
        """Append one metadata-only audit without changing frozen tasks or rules.

        This records the custodian's evidence, not an independent certification.
        Previously registered live exposure still blocks this study, even when
        the added provenance conclusion correctly labels its tasks regression.
        """
        ids, groups = list(exposed_ids), list(exposed_groups)
        _strings(ids)
        _strings(groups)
        if (status not in {"audited_unseen", "regression"} or type(evidence) is not str
                or not evidence.strip()):
            raise ValueError("Provenance resolution requires a status and audit evidence reference")
        with self._transaction() as (protocol, state):
            if (protocol["test_status"] != "unverified" or state.get("provenance_audit") is not None
                    or state["phase"] not in {"prepared", "trained"}):
                raise ValueError("Provenance can be resolved once, before testing and outside learning")
            history = self._load()[0]["history"]
            test_ids = set(protocol["splits"]["test"])
            test_groups = {protocol["groups"][t] for t in test_ids}
            exposed = (bool(test_ids & set(ids + history["exposed_ids"]))
                       or bool(test_groups & set(groups + history["exposed_groups"]))
                       or any(item["touches_test"] for item in state["exposures"]))
            if exposed and status != "regression":
                raise ValueError("Known test contact requires regression status")
            state["provenance_audit"] = dict(status=status, evidence=evidence,
                                             exposed_ids=ids, exposed_groups=groups)

    @staticmethod
    def _unexposed(state):
        if any(item["touches_test"] for item in state["exposures"]):
            raise ValueError("Heldout content was exposed; this study cannot continue")

    def expose(self, ids, reason):
        """Register human or external development contact without deleting history."""
        ids = list(ids)
        _strings(ids)
        if not ids or type(reason) is not str or not reason.strip():
            raise ValueError("Contact needs tasks and a reason")
        with self._transaction() as (protocol, state):
            if not set(ids) <= set(protocol["groups"]):
                raise ValueError("Contact tasks must belong to this study")
            families = {protocol["groups"][t] for t in ids}
            touched = bool(families & {protocol["groups"][t] for t in protocol["splits"]["test"]})
            state["exposures"].append(dict(ids=ids, reason=reason, touches_test=touched))

    def begin_learning(self, parent_id, training_ids, development, confirmation, gate_dict):
        _identity(parent_id)
        with self._transaction() as (protocol, state):
            self._unexposed(state)
            splits = protocol["splits"]
            if state["phase"] not in {"prepared", "recovery_ready"}:
                raise ValueError("Study learning has already been claimed")
            if (list(training_ids) != splits["search_train"] + splits["search_selection"]
                    or list(development) != splits["development"]
                    or list(confirmation) != splits["confirmation"]
                    or gate_dict != protocol["settings"]["gate"]):
                raise ValueError("Learning input differs from the frozen study")
            state.update(phase="learning", baseline_id=parent_id)

    def recover_search(self, source_sha256, evidence):
        """Append an audited engineering migration before any release selection.

        Existing claims and costs remain immutable evidence. Valid search calls
        can be replayed from receipts, never sent to the provider again.
        """
        _identity(source_sha256)
        if not isinstance(evidence, dict) or not evidence.get('cleanup_verified'):
            raise ValueError('Recovery needs verified cleanup evidence')
        with self._transaction() as (_, state):
            self._unexposed(state)
            if (state['phase'] != 'trained' or state['candidate_id'] is not None
                    or state['learning_result']['reason'] != 'proposal_error:SearchError'
                    or any(not c['split'].startswith('search_') for c in state['claims'])):
                raise ValueError('Only pre-release failed searches support engineering recovery')
            for claim in state['claims']:
                trial = claim['evaluation']
                if trial is None or any(v is None for v in trial['usage'].values()):
                    raise ValueError('Unknown requests cannot be replayed')
                if trial['error'] is not None and trial['error'] != 'missing_input':
                    raise ValueError('Unreviewed failure requires explicit recovery support')
            state.setdefault('recoveries', []).append(dict(source_sha256=source_sha256,
                evidence=evidence, previous_result=state['learning_result'],
                previous_state_sha256=_hash(state)))
            for claim in state['claims']:
                if claim['evaluation']['error'] == 'missing_input':
                    claim['engineering_excluded'] = True
            state.update(phase='recovery_ready', engineering_source_sha256=source_sha256)

    @property
    def source_sha256(self):
        manifest, state = self._load()
        return state.get('engineering_source_sha256', manifest['protocol']['settings']['source_sha256'])

    def claim_proposal(self):
        with self._transaction() as (protocol, state):
            self._unexposed(state)
            if (state["phase"] != "learning" or state["candidate_id"] is not None
                    or state["proposals"] >= protocol["settings"]["max_proposals"]):
                raise ValueError("Proposal outside the frozen search allowance")
            state["proposals"] += 1

    def freeze_candidate(self, candidate_id, hypothesis):
        _identity(candidate_id)
        if type(hypothesis) is not str or not hypothesis.strip():
            raise ValueError("Candidate requires a pre-evaluation hypothesis")
        with self._transaction() as (_, state):
            self._unexposed(state)
            if state["phase"] != "learning" or state["candidate_id"] is not None:
                raise ValueError("Final search candidate was already frozen")
            if any(c["evaluation"] is None for c in state["claims"]):
                raise ValueError("Unresolved search evaluations block release selection")
            state.update(candidate_id=candidate_id, hypothesis=hypothesis)

    def claim_evaluation(self, task_id, bundle_id, split):
        _identity(bundle_id)
        with self._transaction() as (protocol, state):
            self._unexposed(state)
            pool = "test" if split in {"baseline_test", "learned_test"} else split
            if pool not in SPLITS or task_id not in protocol["splits"][pool] or split == "test":
                raise ValueError("Task outside its admitted evaluation split")
            claims = state["claims"]
            key = dict(task_id=task_id, bundle_id=bundle_id, split=split)
            same = [c for c in claims if all(c[k] == v for k, v in key.items())]
            if pool.startswith("search_"):
                count = sum(c["split"].startswith("search_") for c in claims)
                if (state["phase"] != "learning" or state["candidate_id"] is not None
                        or count >= protocol["settings"]["max_search_evaluations"]):
                    raise ValueError("Evaluation outside the frozen search allowance")
                if any(c["evaluation"] is None for c in same):
                    raise ValueError("An unknown search attempt cannot be replayed")
                if any(c["evaluation"]["status"] != "complete" or c["evaluation"]["error"] is not None
                       or any(v is None for v in c["evaluation"]["usage"].values()) for c in same):
                    raise ValueError("An invalid search attempt cannot be automatically retried")
            elif pool in {"development", "confirmation"}:
                if (state["phase"] != "learning" or state["candidate_id"] is None
                        or bundle_id not in {state["baseline_id"], state["candidate_id"]} or same):
                    raise ValueError("Release evaluation outside the frozen parent/candidate pair")
                if pool == "confirmation":
                    from .contracts import Usage
                    from .learning import Evaluation, Gate, _assess
                    trials = []
                    for claim in claims:
                        if claim["split"] == "development" and claim["evaluation"] is not None:
                            r = claim["evaluation"]
                            trials.append(Evaluation(**{**r, "usage": Usage(**r["usage"])}))
                    approved, _ = _assess(state["baseline_id"], state["candidate_id"], trials,
                                         protocol["splits"]["development"], Gate(**protocol["settings"]["gate"]))
                    if not approved:
                        raise ValueError("Confirmation cannot run before development approval")
            else:
                expected = state["baseline_id"] if split == "baseline_test" else state["final_id"]
                if state["phase"] != "testing" or bundle_id != expected or same:
                    raise ValueError("Test evaluation outside the one-shot frozen comparison")
            claims.append(dict(**key, evaluation=None))

    def record_evaluation(self, trial, split):
        from .contracts import Usage
        from .learning import Evaluation
        if not isinstance(trial, Evaluation) or not isinstance(trial.usage, Usage):
            raise ValueError("Expected an Evaluation receipt")
        record = json.loads(canonical(asdict(trial)))
        with self._transaction() as (_, state):
            matches = [c for c in state["claims"] if c["task_id"] == trial.task_id
                       and c["bundle_id"] == trial.bundle_id and c["split"] == split
                       and c["evaluation"] is None]
            if len(matches) != 1:
                raise ValueError("No unique pending evaluation claim")
            matches[0]["evaluation"] = record

    def finish_learning(self, result):
        from .learning import LearningResult
        if not isinstance(result, LearningResult):
            raise ValueError("Expected a LearningResult")
        record = result.to_dict()
        with self._transaction() as (protocol, state):
            if state["phase"] != "learning" or result.parent_id != state["baseline_id"]:
                raise ValueError("Learning result does not belong to this study")
            plan = json.loads(result.plan_json)
            splits = protocol["splits"]
            if (list(result.training_ids) != splits["search_train"] + splits["search_selection"]
                    or plan["development"] != splits["development"]
                    or plan["confirmation"] != splits["confirmation"]
                    or plan["heldout"] != splits["test"]
                    or plan["task_groups"] != protocol["groups"]
                    or plan["gate"] != protocol["settings"]["gate"]):
                raise ValueError("Learning result differs from the frozen data and rules")
            candidate_id = result.candidate.identity if result.candidate else None
            if state["candidate_id"] is None:
                if result.approved or result.stages:
                    raise ValueError("Release evaluation requires a frozen candidate")
            elif candidate_id != state["candidate_id"]:
                raise ValueError("Learning result differs from the frozen candidate")
            elif result.hypothesis != state["hypothesis"]:
                raise ValueError("Candidate hypothesis changed after evaluation")
            searched = [c["evaluation"] for c in state["claims"]
                        if c["split"].startswith("search_") and not c.get('engineering_excluded')]
            if searched != ([asdict(t) for t in result.search.trials] if result.search is not None else []):
                raise ValueError("Search receipt differs from admitted search evaluations")
            expected = []
            for stage in result.stages:
                expected.extend(dict(split=stage.split, evaluation=asdict(t)) for t in stage.trials)
            observed = [dict(split=c["split"], evaluation=c["evaluation"]) for c in state["claims"]
                        if c["split"] in {"development", "confirmation"}]
            if expected != observed:
                raise ValueError("Learning receipt differs from admitted release evaluations")
            state.update(phase="trained", final_id=candidate_id if result.approved else state["baseline_id"],
                         learning_result=record, learning_sha256=_hash(record))

    @classmethod
    def _check_test(cls, protocol, state, baseline_id, candidate_id, config_sha256, source_sha256):
        from .contracts import Usage
        from .learning import Evaluation
        cls._unexposed(state)
        if cls._test_status(protocol, state) == "unverified":
            raise ValueError("Test provenance is unverified; record an audit before final evaluation")
        if (state["phase"] != "trained" or baseline_id != state["baseline_id"]
                or candidate_id != state["final_id"]
                or config_sha256 != protocol["settings"]["config_sha256"]
                or source_sha256 != state.get('engineering_source_sha256', protocol["settings"]["source_sha256"])):
            raise ValueError("Test must use the once-frozen candidates, configuration and code")
        if any(c["evaluation"] is None for c in state["claims"]):
            raise ValueError("Unresolved learning calls block final evaluation")
        for claim in state["claims"]:
            if claim.get('engineering_excluded'):
                continue
            receipt = claim["evaluation"]
            trial = Evaluation(**{**receipt, "usage": Usage(**receipt["usage"])})
            if not trial.valid:
                raise ValueError("Invalid learning evaluations block final evaluation")
        result = state["learning_result"]
        allowed_reasons = {"approved", "unchanged_candidate"} | {
            split + ":" + reason for split in ("development", "confirmation")
            for reason in ("quality_regression", "cost_increase", "no_verified_gain")}
        if result["reason"] not in allowed_reasons:
            raise ValueError("Learning engineering failure cannot become a final comparison")

    def check_test(self, baseline_id, candidate_id, config_sha256, source_sha256):
        """Read-only preflight before the custodian opens the sealed task payload."""
        manifest, state = self._load()
        self._check_test(manifest["protocol"], state, baseline_id, candidate_id, config_sha256, source_sha256)

    def begin_test(self, baseline_id, candidate_id, config_sha256, source_sha256):
        with self._transaction() as (protocol, state):
            self._check_test(protocol, state, baseline_id, candidate_id, config_sha256, source_sha256)
            state.update(phase="testing", test_reserved=list(protocol["splits"]["test"]))

    def finish_test(self, report):
        """Keep incomplete/invalid evidence visible; never allow a new test selection."""
        report = json.loads(canonical(report))
        if not isinstance(report, dict):
            raise ValueError("Expected a JSON analysis report")
        from .contracts import Usage
        from .learning import Evaluation
        with self._transaction() as (protocol, state):
            if state["phase"] != "testing":
                raise ValueError("No final test is in progress")
            claims = [c for c in state["claims"] if c["split"] in {"baseline_test", "learned_test"}]
            valid = 0
            for claim in claims:
                record = claim["evaluation"]
                if record is not None:
                    trial = Evaluation(**{**record, "usage": Usage(**record["usage"])})
                    valid += int(trial.valid)
            complete = valid == 2 * len(protocol["splits"]["test"])
            if report.get("complete") is not complete:
                raise ValueError("Report completeness differs from recorded test evidence")
            state.update(phase="complete" if complete else "incomplete", test_report=report,
                         test_report_sha256=_hash(report))
