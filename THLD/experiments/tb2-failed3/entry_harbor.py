import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
OLD=Path('/mnt/sdb/home/lizh639/tb2-hld-v9-failed8-20261022')
# Reuse benchmark infrastructure only. Agent module resolves from this new root.
sys.path.append(str(OLD))
from harbor.trial.trial import Trial
from harbor.environments.docker.docker import DockerEnvironment
from harbor.trial.artifact_handler import ArtifactHandler
from lifecycle_guard import install
install(Trial,DockerEnvironment,ArtifactHandler)
original=Trial._compute_agent_timeout_sec
def timeout(self):
    if self.config.agent.import_path == 'agents:THLD': return 7500
    return original(self)
Trial._compute_agent_timeout_sec=timeout
from harbor.cli.main import app
if __name__=='__main__': sys.exit(app())
