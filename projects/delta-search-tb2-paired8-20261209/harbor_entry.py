"""Enter the existing official Harbor environment with a common solver timeout."""
from harbor.cli.main import app
from harbor.environments.docker.docker import DockerEnvironment
from harbor.trial.artifact_handler import ArtifactHandler
from harbor.trial.trial import Trial
from lifecycle_guard import install

install(Trial, DockerEnvironment, ArtifactHandler)
Trial._compute_agent_timeout_sec = lambda self: 7200
app()
