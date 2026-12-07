import argparse
import json
from pathlib import Path
from common.freeze import freeze, evaluate_frozen
from common.records import ROOT, load
from .search import optimize, validate_config, resolve
from .upstream import verify_lock, utilities


def main():
    parser = argparse.ArgumentParser(description="AFlow GUI adapter (practice results are not benchmark results)")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check")
    check.add_argument("--config", required=True)
    search = sub.add_parser("optimize")
    search.add_argument("--config", required=True)
    search.add_argument("--out", required=True)
    search.add_argument("--dry-run", action="store_true")
    lock = sub.add_parser("freeze")
    lock.add_argument("--candidate", required=True)
    lock.add_argument("--out", required=True)
    test = sub.add_parser("evaluate")
    test.add_argument("--frozen", required=True)
    test.add_argument("--manifest", required=True)
    test.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.command == "check":
        config = load(resolve(args.config))
        validate_config(config, dry_run=config["model"]["provider"] == "mock")
        upstream = verify_lock()
        du, _, _, _ = utilities()
        print(json.dumps(dict(status="ok", upstream=upstream["commit"],
            author_alpha=du.DEFAULT_ALPHA, author_lambda=du.DEFAULT_LAMBDA,
            official_benchmark_ready=config["environment"]["kind"] != "practice",
            candidate_isolation=config.get("isolation", {}).get("backend", "bubblewrap") + ": mandatory OS restrictions before candidate loading"), indent=2))
    elif args.command == "optimize":
        print(optimize(load(resolve(args.config)), args.out, args.dry_run))
    elif args.command == "freeze":
        print(freeze(args.candidate, args.out))
    else:
        result = evaluate_frozen(args.frozen, args.manifest, args.out)
        print(json.dumps(dict(score=result["score"], eligible=result["eligible"], episodes=len(result["episodes"]))))


if __name__ == "__main__":
    main()
