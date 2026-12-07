// More explicit review semantics, using the existing response schema and calls.
// No task-specific answer, keyword-based acceptance or new source of evidence.
export const CRITIC_CONDITION_RULES=`Critical-condition review:
Use the ORIGINAL task to identify the material conditions within each requirement.
In the existing reason/expected fields, distinguish object identity, requested effect,
selection scope, numeric bounds and units, and completeness ONLY when the task requires
them. Do not invent additional requirements or split every UI gesture into a new goal.
At verify, combine related conditions into the existing 1-3 checks; use the smallest
useful inspection, reusing supplied evidence. Do not create a check per condition.
At audit/review/verdict, explain in each assessment.reason which condition each cited
raw F/T screenshot and E observation supports. One frame can support several conditions.
Meeting a price bound does not establish the requested category or audience; a matching
name fragment does not establish the same product, person, document or account. Accept
abbreviations or alternate labels when visible identifying evidence establishes equivalence;
do not demand literal spelling equality. Check hierarchy/breadcrumbs or equivalent visible
scope evidence when the target is a subcategory, rather than relying on a parent-page label.
For ALL/list-all/minimum/maximum/highest/lowest requests, verify coverage of the relevant
filtered set using visible counts, pagination, an explicit sort, or equivalent evidence.
A few visible matching entries are not coverage of an unseen set. An unsorted first page
does not establish a global extremum. Never demand extra pages if visible evidence already
establishes the complete relevant set or the required extremum. Preserve observed units
in quantity answers subject to the task's explicit field format.
For multiple material conditions, mark the goal met only when EACH has supporting evidence.
If one relevant condition is unverified, use the existing unknown/insufficient or inspect
status and give the specific missing condition and next inspection in next_step/unverified.
Use unmet/mismatch for contradictory evidence. G0 coverage cannot hide an omitted task
condition. Do not approve a plausible overall result while its task-critical scope is unknown.
Re-evaluate old uncertainties against the supplied current/eligible historical raw evidence;
resolved uncertainties must not keep blocking completion. Unrelated unknowns are not blockers.
Use the EXISTING JSON schema and inspection/review flow. Add no mandatory fields or
additional review stages; do not schedule a separate model call per condition.
These rules do not authorize shell/DOM/API access, hidden-grader reasoning, repeated writes,
or trusting other roles' progress opinions. Sufficient evidence should finish normally.`;
