"""HLD_GUI: independent, contextual collaboration for five-role hosts."""
from .contracts import Artifact, FunctionHost, Host, Observation, RoleReply, RoleRequest, Usage
from .runtime import Episode, HarnessError, Limits, Segment
from .schema import Bundle, Paradigm, Step
from .learning import Evaluation, Feedback, Gate, LearningResult, Proposal, SearchReceipt, learn
from .registry import Registry
from .study import Study

__version__ = "0.4.2"
__all__ = ["Artifact", "Bundle", "Episode", "FunctionHost", "HarnessError", "Host", "Limits",
           "Observation", "Paradigm", "RoleReply", "RoleRequest", "Segment", "Step", "Usage",
           "Evaluation", "Feedback", "Gate", "LearningResult", "Proposal", "SearchReceipt", "Registry", "Study", "learn"]
