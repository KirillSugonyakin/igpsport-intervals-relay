from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_dockerignore_excludes_local_credentials_and_state():
    rules = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()

    for rule in (
        ".env",
        "*.env",
        "prod.env",
        "data/",
        "*.fit",
        "*.db",
        "*.sqlite*",
        "*.log",
        ".git/",
        ".superpowers/",
    ):
        assert rule in rules
    assert "!.env.example" in rules


def test_public_agentic_documents_are_generic_and_sanitized():
    public = ROOT / "public"
    is_overlay = public.exists()
    if not public.exists():
        public = ROOT
    required = {
        "README.md",
        "AGENTS.md",
        "SECURITY.md",
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
    }

    files = {path.name for path in public.iterdir() if path.is_file()}
    assert required <= files
    if is_overlay:
        assert files == required
    combined = "\n".join(
        (public / name).read_text(encoding="utf-8") for name in required
    ).lower()
    for private_marker in (
        "_".join(("relay", "deploy", "target")),
        "/".join(("", "home", "sugon")),
        ".".join(("wsl", "localhost")),
        " ".join(("production", "server")),
        ".".join(("prod", "env")),
    ):
        assert private_marker not in combined


def test_relay_process_uses_owner_only_file_permissions():
    script = (ROOT / "scripts" / "sync-loop.sh").read_text(encoding="utf-8")

    assert "umask 0077" in script
    assert "umask 0002" not in script
