import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPORTER = ROOT / "scripts" / "export_public_repo.py"
SOURCE_REF = "public-v0.1.0"


def run(args, *, cwd):
    return subprocess.run(
        args,
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
    )


def git(repo, *args):
    return run(["git", *args], cwd=repo)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def committed_source(tmp_path):
    source = tmp_path / "private"
    source.mkdir()
    assert git(source, "init", "-b", "main").returncode == 0
    assert git(source, "config", "user.email", "test@example.invalid").returncode == 0
    assert git(source, "config", "user.name", "Test User").returncode == 0
    write(source / "Dockerfile", "FROM scratch\n")
    write(source / "docker-compose.yml", "services: {}\n")
    write(source / "docker-compose.coros-auth.yml", "services: {}\n")
    write(source / "docker-compose.netdata.yml", "services: {}\n")
    write(source / "netdata" / "coros-relay.conf", "# Test alert\n")
    write(source / "netdata" / "local.conf", "# Local configuration\n")
    write(source / ".env.example", "API_KEY=placeholder\n")
    write(source / ".gitignore", "prod.env\n")
    write(source / ".dockerignore", "prod.env\n")
    write(source / "pytest.ini", "[pytest]\n")
    write(source / "requirements-dev.txt", "pytest\n")
    write(source / "deploy.sh", "#!/usr/bin/env bash\n")
    write(source / "scripts" / "sync-loop.sh", "#!/usr/bin/env bash\n")
    write(source / "tests" / "test_safe.py", "def test_safe():\n    assert True\n")
    write(source / "tests" / "test_intervals_to_coros_poc.py", "# Private research test\n")
    write(source / "data" / "fits" / ".gitkeep", "")
    write(source / "data" / "state" / ".gitkeep", "")
    write(source / "public" / "README.md", "# Public relay\n")
    write(
        source / "public" / "docs" / "configuration.md",
        "# Public configuration\n",
    )
    write(source / "public" / "AGENTS.md", "# Public agent guide\n")
    write(source / "public" / "SECURITY.md", "# Security\n")
    write(source / "public" / "LICENSE", "MIT License\n")
    write(source / "public" / "THIRD_PARTY_NOTICES.md", "# Notices\n")
    write(source / "docs" / "agent-notes" / "private.md", "private deployment note\n")
    assert git(source, "add", ".").returncode == 0
    assert git(source, "commit", "-m", "source").returncode == 0
    assert git(source, "tag", "-a", SOURCE_REF, "-m", "public release").returncode == 0
    return source


def export(source, output):
    return run(
        [
            sys.executable,
            str(EXPORTER),
            "--source-root",
            str(source),
            "--source-ref",
            SOURCE_REF,
            "--output-dir",
            str(output),
        ],
        cwd=source,
    )


def test_export_creates_only_the_public_allowlist(tmp_path):
    source = committed_source(tmp_path)
    output = tmp_path / "public"

    result = export(source, output)

    assert result.returncode == 0, result.stderr
    assert (output / "README.md").read_text() == "# Public relay\n"
    assert (output / "docs" / "configuration.md").read_text() == (
        "# Public configuration\n"
    )
    assert (output / "AGENTS.md").read_text() == "# Public agent guide\n"
    assert (output / "scripts" / "sync-loop.sh").exists()
    assert (output / "tests" / "test_safe.py").exists()
    assert not (output / "tests" / "test_intervals_to_coros_poc.py").exists()
    assert (output / "docker-compose.coros-auth.yml").exists()
    assert (output / "docker-compose.netdata.yml").exists()
    assert (output / "netdata" / "coros-relay.conf").exists()
    assert not (output / "netdata" / "local.conf").exists()
    assert not (output / "public").exists()
    manifest = json.loads((output / ".public-export-manifest.json").read_text())
    assert manifest["format"] == 1
    assert "source_ref" not in manifest
    assert "AGENTS.md" in manifest["files"]
    assert "docs/configuration.md" in manifest["files"]
    assert all("agent-notes" not in path for path in manifest["files"])


def test_export_rejects_a_dirty_source_tree(tmp_path):
    source = committed_source(tmp_path)
    write(source / "uncommitted.txt", "drift\n")

    result = export(source, tmp_path / "public")

    assert result.returncode != 0
    assert "dirty_source" in result.stderr


def test_export_requires_a_public_release_tag(tmp_path):
    source = committed_source(tmp_path)
    result = run(
        [
            sys.executable,
            str(EXPORTER),
            "--source-root",
            str(source),
            "--source-ref",
            "HEAD",
            "--output-dir",
            str(tmp_path / "public"),
        ],
        cwd=source,
    )

    assert result.returncode != 0
    assert "invalid_release_tag" in result.stderr


def test_export_rejects_secret_like_public_content_without_echoing_it(tmp_path):
    source = committed_source(tmp_path)
    marker = "ghp_" + "A" * 36
    write(source / "public" / "README.md", marker + "\n")
    assert git(source, "add", "public/README.md").returncode == 0
    assert git(source, "commit", "-m", "bad public text").returncode == 0
    assert git(source, "tag", "-f", SOURCE_REF).returncode == 0

    result = export(source, tmp_path / "public")

    assert result.returncode != 0
    assert "credential_signature" in result.stderr
    assert marker not in result.stderr


def test_export_rejects_private_email_without_echoing_it(tmp_path):
    source = committed_source(tmp_path)
    marker = "rider" + "@private.example"
    write(source / "public" / "README.md", marker + "\n")
    assert git(source, "add", "public/README.md").returncode == 0
    assert git(source, "commit", "-m", "bad public email").returncode == 0
    assert git(source, "tag", "-f", SOURCE_REF).returncode == 0

    result = export(source, tmp_path / "public")

    assert result.returncode != 0
    assert "private_email" in result.stderr
    assert marker not in result.stderr


def test_export_rejects_windows_user_profile_path_without_echoing_it(tmp_path):
    source = committed_source(tmp_path)
    marker = r"C:\Users\ExamplePerson\private-checkout"
    write(source / "public" / "README.md", marker + "\n")
    assert git(source, "add", "public/README.md").returncode == 0
    assert git(source, "commit", "-m", "bad local path").returncode == 0
    assert git(source, "tag", "-f", SOURCE_REF).returncode == 0

    result = export(source, tmp_path / "public")

    assert result.returncode != 0
    assert "private_marker" in result.stderr
    assert marker not in result.stderr


def test_export_allows_reserved_synthetic_email_domains(tmp_path):
    source = committed_source(tmp_path)
    write(source / "public" / "README.md", "tester@example.test\n")
    assert git(source, "add", "public/README.md").returncode == 0
    assert git(source, "commit", "-m", "synthetic test address").returncode == 0
    assert git(source, "tag", "-f", SOURCE_REF).returncode == 0

    result = export(source, tmp_path / "public")

    assert result.returncode == 0, result.stderr


def test_export_allows_portable_test_runner_markers(tmp_path):
    source = committed_source(tmp_path)
    write(source / "tests" / "test_marker.py", 'TARGET = "RELAY_DEPLOY_TARGET"\n')
    assert git(source, "add", "tests/test_marker.py").returncode == 0
    assert git(source, "commit", "-m", "portable test marker").returncode == 0
    assert git(source, "tag", "-f", SOURCE_REF).returncode == 0

    result = export(source, tmp_path / "public")

    assert result.returncode == 0, result.stderr
