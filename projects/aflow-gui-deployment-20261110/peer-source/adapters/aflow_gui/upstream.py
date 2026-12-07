"""Load the unmodified author utilities from an explicitly pinned checkout."""
import sys
from common.records import ROOT, digest, load


def verify_lock():
    lock = load(ROOT / "upstream-lock.json")
    for name, sha in lock["files"].items():
        if digest(ROOT / "upstream/AFlow" / name) != sha:
            raise ValueError(f"Upstream source hash mismatch: {name}")
    return lock


def utilities():
    verify_lock()
    # Importing source must not write bytecode into the author checkout.
    sys.dont_write_bytecode = True
    author_path = str(ROOT / "upstream/AFlow")
    if author_path not in sys.path:
        sys.path.insert(0, author_path)
    from scripts.optimizer_utils.data_utils import DataUtils
    from scripts.optimizer_utils.experience_utils import ExperienceUtils
    from scripts.optimizer_utils.convergence_utils import ConvergenceUtils
    from scripts.optimizer_utils.graph_utils import GraphUtils
    from scripts.logs import logger
    logger.console_output = False
    return DataUtils, ExperienceUtils, ConvergenceUtils, GraphUtils
