"""Install the scoped V3 review protocol in the candidate staging tree."""
from pathlib import Path


def patch_contract(source: str) -> str:
    marker = "      const answer=await role(e,'semantic_planner',"
    v3 = "process.env.HLD_PLANNER_PROTOCOL==='3'?SEMANTIC_V3:"
    native = "      planner.accept(answer,{...s.evidence,...controls},clock);"
    for anchor in (marker, v3, native):
        if source.count(anchor) != 1:
            raise ValueError(f"unexpected semantic planner source: {anchor!r}")
    source = source.replace(
        marker,
        "      const r6ScopedReview=r6ContractEnabled(planner.state);\n" + marker,
    ).replace(v3, v3[:-1] + "+(r6ScopedReview?R6_REVIEW_GUIDANCE:''):")
    source = source.replace(
        native,
        """      if(r6ScopedReview)
        r6AcceptPlan(planner,answer,{...evidence,...controls},clock,(name,detail)=>record(e,name,detail));
      else planner.accept(answer,{...s.evidence,...controls},clock);""",
    )
    return source + "\n" + Path(__file__).with_suffix(".mjs").read_text(encoding="utf-8")
