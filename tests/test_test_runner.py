from pathlib import Path
from conftest import run_bash


def test_bash_runner_preserves_quoted_values(workspace_tmp_path):
    script = workspace_tmp_path / "a script.sh"
    script.write_text('printf "%s" "$VALUE"\n', newline="\n")
    result = run_bash(
        script, env={"PATH": "/usr/bin:/bin", "VALUE": "space ; $() `literal` ' quote"}
    )
    assert result.returncode == 0
    assert result.stdout == "space ; $() `literal` ' quote"
