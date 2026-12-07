"""Independent, opt-in GUI baseline for additive mechanism experiments.

Importing this package never starts a model, GUI, learner, or experiment.
"""

from .config import ARMS, FEATURE_KEYS, make_config, validate_config
from .graph import initial_graph, iter_roles, validate_graph

__all__ = [
    "ARMS",
    "FEATURE_KEYS",
    "make_config",
    "validate_config",
    "initial_graph",
    "iter_roles",
    "validate_graph",
]
