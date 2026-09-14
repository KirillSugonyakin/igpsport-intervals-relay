import json
import shlex
from pathlib import Path
import pytest
from conftest import bash_path, linux_run, run_bash

ROOT = Path(__file__).resolve().parents[1]


def prepare(path, scenario):
    (path / "deploy.sh").write_text((ROOT / "deploy.sh").read_text(), newline="\n")
    (path / "prod.env").write_text("# synthetic empty config\n", newline="\n")
    bin_dir = path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "fake"
    fake.write_text(
        r"""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
root = Path(os.environ['FAKE_ROOT'])
scenario = os.environ['FAKE_SCENARIO']
with (root/'calls').open('a') as stream:
    stream.write(json.dumps([Path(sys.argv[0]).name,*args])+'\n')
if Path(sys.argv[0]).name == 'git':
    raise SystemExit(1 if scenario == 'pull_failure' else 0)
if 'up' in args:
    if scenario == 'build_failure': raise SystemExit(1)
    (root/'started').touch()
    raise SystemExit(0)
if 'exec' in args:
    old = '11111111-1111-4111-8111-111111111111'
    new = '22222222-2222-4222-8222-222222222222'
    started = (root/'started').exists()
    session = old if not started or scenario == 'old_session' else new
    bad = started and scenario in ('degraded','timeout')
    print(json.dumps(dict(session_id=session,status='degraded' if bad else 'success',cycle=1)))
    rejected = '--different-session' in args and args[args.index('--different-session')+1] == session
    raise SystemExit(1 if bad or rejected else 0)
if 'inspect' in args:
    print('exited unhealthy 0' if scenario == 'exited' else 'running healthy 0')
    raise SystemExit(0)
if 'ps' in args:
    print('fake-container')
    raise SystemExit(0)
raise SystemExit(64)
""",
        newline="\n",
    )
    for name in ("git", "docker"):
        target = bin_dir / name
        target.write_text(fake.read_text(), newline="\n")
        linux_run(["chmod", "+x", bash_path(target)])
    return dict(
        PATH=bash_path(bin_dir) + ":/usr/bin:/bin",
        FAKE_ROOT=bash_path(path),
        FAKE_SCENARIO=scenario,
        DEPLOY_VERIFY_TIMEOUT_SECONDS="2",
        DEPLOY_VERIFY_POLL_SECONDS="1",
    )


def test_deployment_requires_fresh_cycle(workspace_tmp_path):
    env = prepare(workspace_tmp_path, "success")
    result = run_bash(workspace_tmp_path / "deploy.sh", env=env)
    assert result.returncode == 0, result.stderr
    assert "Deploy complete" in result.stdout
    calls = [
        json.loads(line)
        for line in (workspace_tmp_path / "calls").read_text().splitlines()
    ]
    assert any("--force-recreate" in call for call in calls)
    assert any("--different-session" in call for call in calls)


@pytest.mark.parametrize(
    "scenario",
    ["old_session", "degraded", "timeout", "exited", "pull_failure", "build_failure"],
)
def test_deployment_failure_never_reports_complete(workspace_tmp_path, scenario):
    env = prepare(workspace_tmp_path, scenario)
    result = run_bash(workspace_tmp_path / "deploy.sh", env=env)
    assert result.returncode != 0
    assert "Deploy complete" not in result.stdout


def test_missing_env_file_stops_before_build(workspace_tmp_path):
    env = prepare(workspace_tmp_path, "success")
    (workspace_tmp_path / "prod.env").unlink()
    result = run_bash(workspace_tmp_path / "deploy.sh", env=env)
    assert result.returncode != 0
    assert not (workspace_tmp_path / "started").exists()
