from pathlib import Path
R=Path(__file__).resolve().parent
for old,new in [('prepare_phase4.py','prepare_phase5.py'),('deploy_recovery_r4.py','deploy_recovery_r5.py')]:
    (R/new).write_text((R/old).read_text().replace('r4','r5'))
