from pathlib import Path
R=Path(__file__).resolve().parent
for old,new in [('prepare_phase5.py','prepare_phase6.py'),('deploy_recovery_r5.py','deploy_recovery_r6.py'),('migrate_candidates_r5.py','migrate_candidates_r6.py')]:
    (R/new).write_text((R/old).read_text().replace('r5','r6'))
# Generate a source-only efficiency proposal, without validation results as training input.
s=(R/'workflow_from_notes.py').read_text().replace('runtime-r4','runtime-r6').replace('registry-r4','registry-r6')
s=s.replace("out=R/'workflow-from-notes-r4'","out=R/'workflow-efficiency-r6'")
start=s.index("focus='''");end=s.index("'''+json.dumps(prior['experiences'],ensure_ascii=False)",start)
s=s[:start]+'''focus='''+"'''"+'''Propose a different, efficiency-oriented executable workflow hypothesis using only the original
trajectory and source-bound prior notes. No validation outcomes are supplied or may be inferred.
Preserve original role capabilities, immutable task/acceptance, Planner contract authorship,
real observation boundaries and all native guards. Do not swap incompatible contract authors.
Assess deferring routine batch conversion when no contract or planning step needs it: current
raw frames and explicitly pending history are already available to Monitor and Solver. The existing
plan_semantics branch can still force conversion before an actual Planner call. Initial contract
formation should retain necessary conversion. This is a hypothesis, not an established benefit;
do not claim the transport failure was caused or cured by graph structure.
If supported, emit the full changed graph with workflow_sources and up to three supported task/
collaboration lessons. If unsupported, emit an empty proposal with a reason. All source indices,
evidence and applicability rules remain mandatory. Prior unevaluated notes:
''' +s[end:]
(R/'propose_efficiency_r6.py').write_text(s)
s=(R/'start_workflow_notes.py').read_text().replace('workflow-from-notes-r4','workflow-efficiency-r6').replace('workflow_from_notes.py','propose_efficiency_r6.py').replace('workflow-notes','workflow-efficiency-r6')
(R/'start_efficiency_r6.py').write_text(s)
