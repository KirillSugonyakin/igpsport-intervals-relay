import subprocess
from pathlib import Path

from conftest import bash_path, linux_run
from test_public_export import SOURCE_REF, committed_source


ROOT = Path(__file__).resolve().parents[1]
PREPARE = ROOT / "scripts" / "prepare-public-release.sh"


def git(repo, *args):
    return subprocess.run(
        ["git", *args], cwd=repo, text=True, capture_output=True, check=False
    )


def test_prepare_creates_a_review_branch_with_only_exported_files(tmp_path):
    source = committed_source(tmp_path)
    public = tmp_path / "public-repo"
    public.mkdir()
    assert git(public, "init", "-b", "main").returncode == 0

    result = linux_run(
        [
            "bash",
            bash_path(PREPARE),
            "--source-root",
            bash_path(source),
            "--source-ref",
            SOURCE_REF,
            "--public-repo",
            bash_path(public),
            "--branch",
            "main",
        ],
        timeout=20,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert git(public, "branch", "--show-current").stdout.strip() == "main"
    assert (public / "README.md").read_text() == "# Public relay\n"
    assert (public / "AGENTS.md").exists()
    assert (public / "docs" / "configuration.md").read_text() == (
        "# Public configuration\n"
    )
    assert git(public, "status", "--short").stdout


def test_prepare_release_branch_descends_from_existing_public_main(tmp_path):
    source = committed_source(tmp_path)
    public = tmp_path / "public-repo"
    public.mkdir()
    assert git(public, "init", "-b", "main").returncode == 0
    assert git(public, "config", "user.email", "test@example.invalid").returncode == 0
    assert git(public, "config", "user.name", "Test User").returncode == 0
    (public / "README.md").write_text("# Existing public release\n", newline="\n")
    assert git(public, "add", ".").returncode == 0
    assert git(public, "commit", "-m", "initial public release").returncode == 0

    result = linux_run(
        [
            "bash",
            bash_path(PREPARE),
            "--source-root",
            bash_path(source),
            "--source-ref",
            SOURCE_REF,
            "--public-repo",
            bash_path(public),
            "--branch",
            "release/v0.1.0",
        ],
        timeout=20,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert git(public, "merge-base", "--is-ancestor", "main", "release/v0.1.0").returncode == 0


def test_prepare_refuses_to_overwrite_a_dirty_public_clone(tmp_path):
    source = committed_source(tmp_path)
    public = tmp_path / "public-repo"
    public.mkdir()
    assert git(public, "init", "-b", "main").returncode == 0
    (public / "notes.txt").write_text("keep me\n", newline="\n")

    result = linux_run(
        [
            "bash",
            bash_path(PREPARE),
            "--source-root",
            bash_path(source),
            "--source-ref",
            SOURCE_REF,
            "--public-repo",
            bash_path(public),
            "--branch",
            "main",
        ],
        timeout=20,
        check=False,
    )

    assert result.returncode != 0
    assert "dirty_public_repo" in result.stderr
    assert (public / "notes.txt").exists()


def test_prepare_refuses_a_clone_with_ignored_files(tmp_path):
    source = committed_source(tmp_path)
    public = tmp_path / "public-repo"
    public.mkdir()
    assert git(public, "init", "-b", "main").returncode == 0
    (public / ".git/info/exclude").write_text("local.env\n", encoding="utf-8")
    (public / "local.env").write_text("keep me\n", encoding="utf-8")

    result = linux_run(
        [
            "bash", bash_path(PREPARE), "--source-root", bash_path(source),
            "--source-ref", SOURCE_REF, "--public-repo", bash_path(public),
            "--branch", "main",
        ],
        timeout=20,
        check=False,
    )

    assert result.returncode != 0
    assert "dirty_public_repo" in result.stderr
    assert (public / "local.env").read_text(encoding="utf-8") == "keep me\n"
