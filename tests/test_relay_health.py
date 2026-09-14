import json
import subprocess
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
import pytest
from relay_health import check_health

NOW = datetime(2026, 9, 8, 12, tzinfo=timezone.utc)
SESSION = "11111111-1111-4111-8111-111111111111"


def health(**changes):
    result = dict(
        session_id=SESSION,
        mode="upload-workouts",
        interval=1800,
        cycle=1,
        status="success",
        stage="complete",
        started_at="2026-09-08T11:00:00Z",
        finished_at="2026-09-08T11:30:00Z",
        last_success_at="2026-09-08T11:30:00Z",
        last_completion_status="success",
    )
    return dict(result, **changes)


def test_success_and_next_running_cycle_stay_healthy():
    assert check_health(health(), now=NOW)
    assert check_health(
        health(
            mode="sync-activities,upload-workouts",
            interval=600,
            last_success_at="2026-09-08T11:50:00Z",
        ),
        now=NOW,
    )
    assert check_health(
        health(status="running", stage="sync", finished_at=None), now=NOW
    )
    assert check_health(
        health(mode="sync-rider-settings", interval=86400), now=NOW
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "starting"},
        {"status": "degraded"},
        {"status": "failure"},
        {"last_success_at": None},
        {"last_success_at": "bad"},
        {"interval": True},
        {"status": "running", "last_completion_status": "degraded"},
    ],
)
def test_unhealthy_states_fail(changes):
    assert not check_health(health(**changes), now=NOW)


def test_stale_or_previous_session_fails():
    assert not check_health(health(), now=NOW + timedelta(minutes=11))
    assert not check_health(health(), now=NOW, different_session=SESSION)
    assert check_health(
        health(), now=NOW, different_session="22222222-2222-4222-8222-222222222222"
    )


@pytest.mark.parametrize(
    "mode",
    [
        "",
        "sync-activities,",
        "sync-activities,sync-activities",
        "sync-activities,surprise",
    ],
)
def test_invalid_mode_lists_are_unhealthy(mode):
    assert not check_health(health(mode=mode), now=NOW)


def test_cli_resets_session_and_requires_completed_cycle(tmp_path):
    script = Path(__file__).parents[1] / "scripts/relay_health.py"
    path = tmp_path / "health.json"

    def run(*args):
        return subprocess.run(
            [sys.executable, str(script), *args, "--path", str(path)],
            capture_output=True,
            text=True,
        )

    assert run("check").returncode == 1
    assert (
        run(
            "start",
            "--session-id",
            SESSION,
            "--mode",
            "upload-workouts",
            "--interval",
            "1800",
        ).returncode
        == 0
    )
    assert run("check").returncode == 1
    assert run("cycle-start", "--cycle", "1").returncode == 0
    assert run("finish", "--status", "success", "--stage", "complete").returncode == 0
    assert run("check").returncode == 0
    assert run("cycle-start", "--cycle", "2").returncode == 0
    assert run("check").returncode == 0
    assert run("finish", "--status", "degraded", "--stage", "lifecycle").returncode == 0
    assert run("check").returncode == 1
    assert (
        run(
            "start",
            "--session-id",
            SESSION,
            "--mode",
            "upload-workouts",
            "--interval",
            "1800",
        ).returncode
        == 0
    )
    assert json.loads(path.read_text())["last_success_at"] is None
    path.write_text("private-sentinel")
    result = run("check")
    assert result.returncode == 1
    assert "private-sentinel" not in result.stdout + result.stderr
