"""Resource and request settings shared with the comparison method."""
from dataclasses import dataclass

from sage.agent import Limits


@dataclass(frozen=True)
class Profile:
    max_decisions: int
    max_calls: int
    output_tokens: int
    model: str = "glm-5.3-flash"
    reasoning_effort: str = "low"
    request_timeout: int = 180
    solver_image_detail: str | None = None
    review_image_detail: str | None = "high"
    max_seconds: int = 7200

    def __post_init__(self):
        for value in (self.max_decisions, self.max_calls, self.output_tokens, self.request_timeout, self.max_seconds):
            if type(value) is not int or value <= 0:
                raise ValueError("profile limits must be positive integers")
        if not self.model or self.reasoning_effort not in ("low", "medium", "high"):
            raise ValueError("invalid model or reasoning effort")
        if any(d not in (None, "high", "auto", "low")
                                 for d in (self.solver_image_detail, self.review_image_detail)):
            raise ValueError("invalid image detail")

    def limits(self):
        return Limits(max_actions=self.max_decisions, max_calls=self.max_calls,
                      solver_tokens=self.output_tokens, review_tokens=self.output_tokens)


# OSWorld-V2 GLM/VLAA deployment profile. The outer harness enforces its wall-clock deadline.
PROFILE = Profile(max_decisions=50, max_calls=150, output_tokens=8192)
