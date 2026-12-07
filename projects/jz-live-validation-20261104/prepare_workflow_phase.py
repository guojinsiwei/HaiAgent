from pathlib import Path
R=Path(__file__).resolve().parent
s=(R/'recover_learning_r4.py').read_text()
s=s.replace("out=R/'learning-recovery-r4'","out=R/'workflow-proposal-r4'")
(R/'propose_workflow_r4.py').write_text(s)
s=(R/'start_recovery_r4.py').read_text().replace('learning-recovery-r4','workflow-proposal-r4').replace('recover_learning_r4.py','propose_workflow_r4.py').replace('recovery-r4.stdout','workflow-proposal.stdout').replace('recovery-r4.stderr','workflow-proposal.stderr').replace('recovery-r4-launch','workflow-proposal-launch')
(R/'start_workflow_proposal.py').write_text(s)
