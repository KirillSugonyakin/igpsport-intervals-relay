from pathlib import Path

DEPLOY_TEXT = Path("deploy.sh").read_text(encoding="utf-8")
COMPOSE_TEXT = Path("docker-compose.yml").read_text(encoding="utf-8")
DOCKERFILE_TEXT = Path("Dockerfile").read_text(encoding="utf-8")


def test_compose_uses_sempre_style_env_file_and_restart_policy():
    assert "- ${ENV_FILE:-prod.env}" in COMPOSE_TEXT
    assert "restart: unless-stopped" in COMPOSE_TEXT


def test_compose_persists_fit_downloads():
    assert "./data/fits:/data/fits" in COMPOSE_TEXT


def test_compose_persists_sqlite_state():
    assert "./data/state:/data/state" in COMPOSE_TEXT


def test_dockerfile_pins_reviewed_intervalssync_fork_commit():
    assert (
        "ARG INTERVALSSYNC_REPOSITORY="
        "https://github.com/KirillSugonyakin/intervalssync.git"
    ) in DOCKERFILE_TEXT
    assert (
        "ARG INTERVALSSYNC_REF="
        "6c2b84e1cb5c705121f0063ccebb80e00122b8e3"
    ) in DOCKERFILE_TEXT
    assert (
        '"intervalssync[coros-password] @ git+${INTERVALSSYNC_REPOSITORY}@${INTERVALSSYNC_REF}"'
        in DOCKERFILE_TEXT
    )


def test_dockerfile_copies_state_recorder():
    assert (
        "COPY scripts/record-sync-state.py /app/scripts/record-sync-state.py"
        in DOCKERFILE_TEXT
    )
    assert (
        "COPY scripts/collect-workout-lifecycle-inputs.py "
        "/app/scripts/collect-workout-lifecycle-inputs.py"
    ) in DOCKERFILE_TEXT
    assert (
        "COPY scripts/snapshot-workout-events.py "
        "/app/scripts/snapshot-workout-events.py"
    ) in DOCKERFILE_TEXT
    assert (
        "COPY scripts/reconcile-workout-state.py "
        "/app/scripts/reconcile-workout-state.py"
    ) in DOCKERFILE_TEXT


def test_build_context_excludes_credentials_state_and_local_artifacts():
    rules = Path(".dockerignore").read_text(encoding="utf-8").splitlines()
    for rule in (
        ".env", "*.env", "prod.env", "data/", "*.fit", "*.db",
        "*.sqlite*", "*.log", ".git/", ".worktrees/", ".venv/",
        ".superpowers/", "__pycache__/",
    ):
        assert rule in rules
    assert "!.env.example" in rules
