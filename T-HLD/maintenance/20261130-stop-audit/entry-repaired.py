import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
import os
OLD=Path(os.environ['THLD_BENCH_ROOT'])
# Reuse benchmark infrastructure only. Agent module resolves from this new root.
sys.path.append(str(OLD))
from harbor.trial.trial import Trial
from harbor.environments.docker.docker import DockerEnvironment
from harbor.trial.artifact_handler import ArtifactHandler
from verifier_prerequisite import install as install_prerequisites
install_prerequisites()
from lifecycle_guard import install
install(Trial,DockerEnvironment,ArtifactHandler)
import json
original_phase=Trial._run_agent_phase
async def timed_phase(self,*args,**kwargs):
    kwargs['timeout_sec']=7500.0
    (self.paths.trial_dir/'effective-agent-timeout.json').write_text(json.dumps(dict(timeout_sec=7500,inner_timeout_sec=7200)))
    return await original_phase(self,*args,**kwargs)
Trial._run_agent_phase=timed_phase
from environment_start import install as install_environment_start
install_environment_start(Trial,DockerEnvironment)
from harbor.cli.main import app
if __name__=='__main__': sys.exit(app())
