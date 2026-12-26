from conftest import bash_path, linux_run, run_bash
import os
import json
import shlex
import shutil
import stat
import subprocess
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "sync-loop.sh"


to_wsl_path = bash_path


def make_fake_intervalssync(
    tmp_path: Path,
    *,
    sync_failures: int = 0,
    hang_mode: str = "",
    hang_cycles: int = 0,
    ignore_timeout_term: bool = False,
    spawn_hanging_descendant: bool = False,
    self_sigkill_delay: str = "",
    rider_failures: int = 0,
    check_exit_code: int = 0,
) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "intervalssync"
    fake.write_text(
        f"""#!/usr/bin/env bash
set -Eeuo pipefail
echo "$*" >> "$INTERVALSSYNC_FAKE_LOG"
if [[ "$1" == "check" ]]; then
  printf '{{"ok": true, "source": "igpsport"}}\\n'
  exit {check_exit_code}
fi
if [[ "$1" == "{hang_mode}" ]]; then
  hang_count_file="${{INTERVALSSYNC_FAKE_COUNT_FILE}}.hang"
  hang_count=0
  if [[ -f "$hang_count_file" ]]; then
    hang_count="$(cat "$hang_count_file")"
  fi
  hang_count=$((hang_count + 1))
  echo "$hang_count" > "$hang_count_file"
  if (( hang_count <= {hang_cycles} )); then
    if [[ -n "{self_sigkill_delay}" ]]; then
      sleep "{self_sigkill_delay}"
      kill -KILL $$
    fi
    if [[ "{int(ignore_timeout_term)}" == 1 ]]; then
      trap '' TERM
    else
      trap 'touch "$INTERVALSSYNC_FAKE_TIMEOUT_MARKER"; exit 143' TERM
    fi
    if [[ "{int(spawn_hanging_descendant)}" == 1 ]]; then
      (
        trap '' TERM
        while true; do
          printf x >> "$INTERVALSSYNC_FAKE_HEARTBEAT_FILE"
          sleep 0.1
        done
      ) &
      echo $! > "$INTERVALSSYNC_FAKE_DESCENDANT_PID_FILE"
    fi
    while true; do sleep 1; done
  fi
fi
if [[ -n "${{FAKE_STDERR:-}}" ]]; then printf '%s\\n' "$FAKE_STDERR" >&2; fi
if [[ -n "${{FAKE_PAYLOAD:-}}" ]]; then printf '%s\\n' "$FAKE_PAYLOAD"; exit 0; fi
if [[ "$1" == "sync" ]]; then
  count_file="${{INTERVALSSYNC_FAKE_COUNT_FILE}}"
  count=0
  if [[ -f "$count_file" ]]; then
    count="$(cat "$count_file")"
  fi
  count=$((count + 1))
  echo "$count" > "$count_file"
  if (( count <= {sync_failures} )); then
    printf '{{"ok": false, "source": "igpsport", "listed": 0, "uploaded": 0, "skipped": 0, "failed": 1, "downloaded": 0}}\\n'
    exit 1
  fi
  printf '{{"ok": true, "source": "igpsport", "listed": 2, "uploaded": 1, "linked": 0, "skipped": 1, "failed": 0, "downloaded": 1}}\\n'
  exit 0
fi
if [[ "$1" == "upload-workouts" ]]; then
  mkdir -p "$XDG_CONFIG_HOME/intervalssync-cli"
  printf '{{"uploaded_workouts": {{"12345": 67890}}}}\\n' > "$XDG_CONFIG_HOME/intervalssync-cli/config.json"
  count_file="${{INTERVALSSYNC_FAKE_COUNT_FILE}}"
  count=0
  if [[ -f "$count_file" ]]; then
    count="$(cat "$count_file")"
  fi
  count=$((count + 1))
  echo "$count" > "$count_file"
  printf '{{"ok": true, "source": "igpsport", "listed": 2, "uploaded": 1, "skipped": 1, "failed": 0, "uploaded_map": {{"12345": 67890}}}}\\n'
  exit 0
fi
if [[ "$1" == "export-coros-activities" ]]; then
  printf '{{"ok": true, "listed": 1, "verified": 1, "unsupported": 1}}\n'
  exit 0
fi
if [[ "$1" == "sync-rider-settings" ]]; then
  count_file="${{INTERVALSSYNC_FAKE_COUNT_FILE}}.rider"
  count=0
  if [[ -f "$count_file" ]]; then
    count="$(cat "$count_file")"
  fi
  count=$((count + 1))
  echo "$count" > "$count_file"
  if (( count <= {rider_failures} )); then
    printf '{{"ok": false, "source": "igpsport", "selected": 10, "updated": 0, "verified": 0, "unchanged": 0, "source_missing": 0, "failed": 1}}\n'
    exit 1
  fi
  printf '{{"ok": true, "source": "igpsport", "selected": 10, "updated": 2, "verified": 2, "unchanged": 8, "source_missing": 0, "failed": 0, "field_statuses": {{"ftp": "verified"}}}}\n'
  exit 0
fi
echo "unexpected command: $*" >&2
exit 64
""",
        encoding="utf-8",
        newline="\n",
    )
    linux_run(["chmod", "+x", to_wsl_path(fake)])
    return bin_dir


def test_runtime_database_is_owner_only(workspace_tmp_path):
    env = base_env(workspace_tmp_path, make_fake_intervalssync(workspace_tmp_path))
    result = run_script(env)
    assert result.returncode == 0, result.stderr
    database = workspace_tmp_path / "state" / "relay.db"
    assert int(stat_mode(database), 8) & 0o077 == 0


def base_env(tmp_path: Path, bin_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{to_wsl_path(bin_dir)}:/usr/local/bin:/usr/bin:/bin",
            "INTERVALSSYNC_FAKE_LOG": to_wsl_path(tmp_path / "commands.log"),
            "INTERVALSSYNC_FAKE_COUNT_FILE": to_wsl_path(tmp_path / "count"),
            "INTERVALSSYNC_IGPSPORT_USER": "user@example.test",
            "INTERVALSSYNC_IGPSPORT_PASSWORD": "super-secret-password",
            "INTERVALSSYNC_INTERVALS_API_KEY": "super-secret-api-key",
            "INTERVALSSYNC_IGPSPORT_REGION": "international",
            "INTERVALSSYNC_ENV_FILE": to_wsl_path(tmp_path / "upstream.env"),
            "FIT_DOWNLOAD_DIR": to_wsl_path(tmp_path / "fits"),
            "STATE_DIR": to_wsl_path(tmp_path / "state"),
            "SQLITE_DB_PATH": to_wsl_path(tmp_path / "state" / "relay.db"),
            "RUN_ONCE": "true",
            "RELAY_HEALTH_FILE": to_wsl_path(tmp_path / "health.json"),
            "WORKOUT_LIFECYCLE_COLLECTOR": to_wsl_path(
                ROOT / "tests/fake_workout_collector.py"
            ),
        }
    )
    return env


def run_script(
    env: dict[str, str], *, timeout: int = 15
) -> subprocess.CompletedProcess[str]:
    exports = " ".join(
        f"{key}={shlex.quote(value)}"
        for key, value in env.items()
        if key
        in {
            "PATH",
            "INTERVALSSYNC_FAKE_LOG",
            "INTERVALSSYNC_FAKE_COUNT_FILE",
            "INTERVALSSYNC_FAKE_TIMEOUT_MARKER",
            "INTERVALSSYNC_FAKE_HEARTBEAT_FILE",
            "INTERVALSSYNC_FAKE_DESCENDANT_PID_FILE",
            "INTERVALSSYNC_IGPSPORT_USER",
            "INTERVALSSYNC_IGPSPORT_PASSWORD",
            "INTERVALSSYNC_INTERVALS_API_KEY",
            "INTERVALSSYNC_IGPSPORT_REGION",
            "INTERVALSSYNC_ENV_FILE",
            "FIT_DOWNLOAD_DIR",
            "STATE_DIR",
            "SQLITE_DB_PATH",
            "RUN_ONCE",
            "CHECK_ONLY",
            "MAX_CYCLES",
            "MAX_ACTIVITIES",
            "KEEP_FIT_FILES",
            "SYNC_INTERVAL_SECONDS",
            "RELAY_MODE",
            "RELAY_MODES",
            "COROS_EXPORT_START_DATE",
            "COROS_METRICS_FILE",
            "ACTIVITY_SYNC_INTERVAL_SECONDS",
            "ACTIVITY_SYNC_TIMEOUT_SECONDS",
            "WORKOUT_SYNC_INTERVAL_SECONDS",
            "WORKOUT_SYNC_TIMEOUT_SECONDS",
            "RIDER_SETTINGS_SYNC_ENABLED",
            "RIDER_SETTINGS_SYNC_SPORT",
            "RIDER_SETTINGS_SYNC_FIELDS",
            "RIDER_SETTINGS_SYNC_INTERVAL_SECONDS",
            "RIDER_SETTINGS_SYNC_RETRY_SECONDS",
            "RIDER_SETTINGS_SYNC_TIMEOUT_SECONDS",
            "WORKOUT_DAYS_AHEAD",
            "WORKOUT_DELETE_GRACE_CYCLES",
            "WORKOUT_LIFECYCLE_FAKE_LOG",
            "WORKOUT_LIFECYCLE_COLLECTOR",
            "WORKOUT_EVENT_SNAPSHOTTER",
            "WORKOUT_STATE_RECONCILER",
            "ACTIVITY_TYPE",
            "FAKE_PAYLOAD",
            "FAKE_STDERR",
            "STATE_RECORDER",
            "RELAY_HEALTH_FILE",
            "FAKE_CALENDAR_FAIL",
            "FAKE_REMOTE_FAIL",
            "FAKE_INVALID_REMOTE",
            "FAKE_EVENT_NAME",
        }
    )
    command = f"env -i {exports} bash {shlex.quote(to_wsl_path(SCRIPT))}"
    return linux_run(["bash", "-lc", command], timeout=timeout, check=False)


def query_sqlite_rows(db_path, sql):
    code = (
        "import json,sqlite3; conn=sqlite3.connect("
        + repr(bash_path(db_path))
        + "); print(json.dumps(conn.execute("
        + repr(sql)
        + ").fetchall()))"
    )
    return json.loads(linux_run(["python3", "-c", code]).stdout)


def make_fake_lifecycle_script(tmp_path: Path, name: str) -> Path:
    script = tmp_path / name
    script.write_text(
        f"""#!/usr/bin/env bash
set -Eeuo pipefail
echo "{name} $*" >> "$WORKOUT_LIFECYCLE_FAKE_LOG"
while (($#)); do
  case "$1" in
    --events-json|--live-ids-json)
      shift
      if [[ -n "${{1:-}}" && ! -s "$1" ]]; then
        if [[ "$1" == *live* ]]; then
          printf '[67890]\\n' > "$1"
        else
          printf '[{{"id":12345,"category":"WORKOUT","type":"Ride","name":"Test workout","start_date_local":"2026-09-08T00:00:00","workout_doc":{{"steps":[{{"duration":60}}]}}}}]\\n' > "$1"
        fi
      fi
      ;;
  esac
  shift || true
done
""",
        encoding="utf-8",
        newline="\n",
    )
    linux_run(["chmod", "+x", to_wsl_path(script)])
    return script


def stat_mode(path):
    return linux_run(["stat", "-c", "%a", bash_path(path)]).stdout.strip()


def test_missing_required_config_fails_before_sync(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)
    env.pop("INTERVALSSYNC_IGPSPORT_PASSWORD")

    result = run_script(env)

    assert result.returncode == 2
    assert (
        "Missing required environment variable: INTERVALSSYNC_IGPSPORT_PASSWORD"
        in result.stderr
    )
    assert not (tmp_path / "commands.log").exists()


def test_writes_private_upstream_env_and_invokes_check_then_sync(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)
    env["MAX_ACTIVITIES"] = "7"
    env["KEEP_FIT_FILES"] = "true"

    result = run_script(env)

    assert result.returncode == 0
    commands = (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()
    assert commands[0].startswith("check --env-file ")
    assert commands[0].endswith(" --json")
    assert commands[1].startswith("sync --env-file ")
    assert " --json" in commands[1]
    assert " --max-activities 7" in commands[1]
    assert f" --download-dir {to_wsl_path(tmp_path / 'fits')}" in commands[1]
    assert " --keep-files" in commands[1]

    upstream_env = tmp_path / "upstream.env"
    contents = upstream_env.read_text(encoding="utf-8")
    assert "INTERVALSSYNC_IGPSPORT_USER=user@example.test" in contents
    assert "INTERVALSSYNC_IGPSPORT_PASSWORD=super-secret-password" in contents
    assert "INTERVALSSYNC_INTERVALS_API_KEY=super-secret-api-key" in contents
    assert stat_mode(upstream_env) == "600"
    assert "super-secret-password" not in result.stdout
    assert "super-secret-api-key" not in result.stdout


def test_secret_env_and_state_files_are_owner_only(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)
    env["RELAY_MODE"] = "upload-workouts"

    result = run_script(env)

    assert result.returncode == 0
    assert stat_mode(tmp_path / "upstream.env") == "600"
    assert stat_mode(tmp_path / "state" / "relay.db") == "600"


def test_default_relay_mode_runs_activity_sync(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)

    result = run_script(env)

    assert result.returncode == 0
    commands = (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()
    assert commands[1].startswith("sync --env-file ")
    assert not any(line.startswith("upload-workouts ") for line in commands)
    assert not any(line.startswith("sync-rider-settings ") for line in commands)


def test_enabled_rider_sync_runs_immediately_after_configured_modes(workspace_tmp_path):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path))
    env.update(
        RELAY_MODES="sync-activities,upload-workouts",
        RIDER_SETTINGS_SYNC_ENABLED="true",
        RIDER_SETTINGS_SYNC_FIELDS="hr_zones,power_zones",
    )

    result = run_script(env)

    assert result.returncode == 0, result.stderr
    commands = (path / "commands.log").read_text().splitlines()
    assert [line.split()[0] for line in commands] == [
        "check",
        "sync",
        "upload-workouts",
        "sync-rider-settings",
    ]
    assert " --sport Ride" in commands[-1]
    assert " --fields hr_zones,power_zones" in commands[-1]
    assert " --json" in commands[-1]
    assert "--show-values" not in commands[-1]


def test_explicit_manual_rider_mode_runs_while_automatic_sync_is_disabled(
    workspace_tmp_path,
):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path))
    env.update(
        RELAY_MODE="sync-rider-settings",
        RIDER_SETTINGS_SYNC_ENABLED="false",
        RIDER_SETTINGS_SYNC_FIELDS="",
    )

    result = run_script(env)

    assert result.returncode == 0, result.stderr
    commands = (path / "commands.log").read_text().splitlines()
    assert [line.split()[0] for line in commands] == ["check", "sync-rider-settings"]
    assert " --fields " not in commands[-1]
    health = json.loads((path / "health.json").read_text())
    assert health["mode"] == "sync-rider-settings"
    assert health["interval"] == 86400


def test_enabled_rider_mode_is_appended_only_once_when_explicit(workspace_tmp_path):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path))
    env.update(
        RELAY_MODES="sync-activities,sync-rider-settings",
        RIDER_SETTINGS_SYNC_ENABLED="true",
    )

    result = run_script(env)

    assert result.returncode == 0, result.stderr
    commands = (path / "commands.log").read_text().splitlines()
    assert sum(line.startswith("sync-rider-settings ") for line in commands) == 1


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("RIDER_SETTINGS_SYNC_ENABLED", "sometimes"),
        ("RIDER_SETTINGS_SYNC_SPORT", "Run"),
        ("RIDER_SETTINGS_SYNC_INTERVAL_SECONDS", "0"),
        ("RIDER_SETTINGS_SYNC_RETRY_SECONDS", "0"),
        ("RIDER_SETTINGS_SYNC_FIELDS", "ftp,,lthr"),
        ("RIDER_SETTINGS_SYNC_FIELDS", "ftp,ftp"),
        ("RIDER_SETTINGS_SYNC_FIELDS", "unknown"),
    ],
)
def test_invalid_rider_configuration_fails_before_upstream_check(
    workspace_tmp_path, name, value
):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path))
    env[name] = value

    result = run_script(env)

    assert result.returncode == 2
    assert not (path / "commands.log").exists()


@pytest.mark.parametrize(
    "name",
    [
        "ACTIVITY_SYNC_TIMEOUT_SECONDS",
        "WORKOUT_SYNC_TIMEOUT_SECONDS",
        "RIDER_SETTINGS_SYNC_TIMEOUT_SECONDS",
    ],
)
@pytest.mark.parametrize("value", ["0", "invalid"])
def test_invalid_operation_timeout_fails_before_upstream_check(
    workspace_tmp_path, name, value
):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path))
    env[name] = value

    result = run_script(env)

    assert result.returncode == 2
    assert not (path / "commands.log").exists()


def test_rider_success_uses_configured_success_cadence(workspace_tmp_path):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path))
    env.update(
        RELAY_MODE="sync-rider-settings",
        RUN_ONCE="false",
        MAX_CYCLES="2",
        RIDER_SETTINGS_SYNC_INTERVAL_SECONDS="1",
        RIDER_SETTINGS_SYNC_RETRY_SECONDS="60",
    )

    result = run_script(env)

    assert result.returncode == 0, result.stderr
    commands = (path / "commands.log").read_text().splitlines()
    assert sum(line.startswith("sync-rider-settings ") for line in commands) == 2


def test_rider_failure_retries_on_retry_cadence_and_recovers_health(workspace_tmp_path):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path, rider_failures=1))
    env.update(
        RELAY_MODES="sync-activities,sync-rider-settings",
        RUN_ONCE="false",
        MAX_CYCLES="2",
        ACTIVITY_SYNC_INTERVAL_SECONDS="60",
        RIDER_SETTINGS_SYNC_INTERVAL_SECONDS="60",
        RIDER_SETTINGS_SYNC_RETRY_SECONDS="1",
    )

    result = run_script(env)

    assert result.returncode == 0, result.stderr
    rows = query_sqlite_rows(
        path / "state" / "relay.db",
        "select mode,status from sync_runs order by id",
    )
    assert rows == [
        ["sync-activities", "success"],
        ["sync-rider-settings", "failure"],
        ["sync-rider-settings", "success"],
    ]
    health = json.loads((path / "health.json").read_text())
    assert health["status"] == "success"


def test_rider_failure_remains_unhealthy_when_later_workout_mode_succeeds(
    workspace_tmp_path,
):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path, rider_failures=1))
    env["RELAY_MODES"] = "sync-rider-settings,upload-workouts"

    result = run_script(env)

    assert result.returncode == 1
    assert query_sqlite_rows(
        path / "state" / "relay.db",
        "select mode,status from sync_runs order by id",
    ) == [
        ["sync-rider-settings", "failure"],
        ["upload-workouts", "success"],
    ]
    health = json.loads((path / "health.json").read_text())
    assert health["status"] == "failure"


def test_upload_workouts_mode_runs_workout_export_once(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)
    env["RELAY_MODE"] = "upload-workouts"
    env["WORKOUT_DAYS_AHEAD"] = "7"
    env["RUN_ONCE"] = "true"

    result = run_script(env)

    assert result.returncode == 0
    commands = (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()
    assert commands[0].startswith("check --env-file ")
    assert commands[1].startswith("upload-workouts --env-file ")
    assert " --json" in commands[1]
    assert " --workout-days-ahead 7" in commands[1]


def test_explicit_mode_list_runs_each_mode_and_records_each_result(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    env = base_env(tmp_path, make_fake_intervalssync(tmp_path))
    env["RELAY_MODES"] = "sync-activities,upload-workouts"

    result = run_script(env)

    assert result.returncode == 0, result.stderr
    commands = (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()
    assert [line.split()[0] for line in commands] == [
        "check",
        "sync",
        "upload-workouts",
    ]
    assert query_sqlite_rows(
        tmp_path / "state" / "relay.db",
        "select mode, status from sync_runs order by id",
    ) == [
        ["sync-activities", "success"],
        ["upload-workouts", "success"],
    ]
    health = json.loads((tmp_path / "health.json").read_text(encoding="utf-8"))
    assert health["mode"] == "sync-activities,upload-workouts"
    assert health["status"] == "success"


def test_mode_list_uses_independent_intervals(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    env = base_env(tmp_path, make_fake_intervalssync(tmp_path))
    env.update(
        RELAY_MODES="sync-activities,upload-workouts",
        ACTIVITY_SYNC_INTERVAL_SECONDS="0",
        WORKOUT_SYNC_INTERVAL_SECONDS="60",
        RUN_ONCE="false",
        MAX_CYCLES="4",
    )

    result = run_script(env)

    assert result.returncode == 0, result.stderr
    commands = (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()
    assert sum(line.startswith("sync ") for line in commands) == 4
    assert sum(line.startswith("upload-workouts ") for line in commands) == 1


@pytest.mark.parametrize(
    "modes",
    [
        "",
        "sync-activities,",
        ",upload-workouts",
        "sync-activities,,upload-workouts",
        "sync-activities,sync-activities",
        "sync-activities,surprise",
    ],
)
def test_invalid_explicit_mode_list_fails_before_upstream_check(
    workspace_tmp_path, modes
):
    tmp_path = workspace_tmp_path
    env = base_env(tmp_path, make_fake_intervalssync(tmp_path))
    env["RELAY_MODES"] = modes

    result = run_script(env)

    assert result.returncode == 2
    assert not (tmp_path / "commands.log").exists()


def test_singular_and_list_mode_settings_are_rejected_together(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    env = base_env(tmp_path, make_fake_intervalssync(tmp_path))
    env["RELAY_MODE"] = "sync-activities"
    env["RELAY_MODES"] = "sync-activities,upload-workouts"

    result = run_script(env)

    assert result.returncode == 2
    assert not (tmp_path / "commands.log").exists()


def test_combined_run_stays_failed_when_later_mode_succeeds(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    env = base_env(tmp_path, make_fake_intervalssync(tmp_path, sync_failures=1))
    env["RELAY_MODES"] = "sync-activities,upload-workouts"

    result = run_script(env)

    assert result.returncode == 1
    assert query_sqlite_rows(
        tmp_path / "state" / "relay.db",
        "select mode, status from sync_runs order by id",
    ) == [
        ["sync-activities", "failure"],
        ["upload-workouts", "success"],
    ]
    health = json.loads((tmp_path / "health.json").read_text(encoding="utf-8"))
    assert health["status"] == "failure"


def test_upload_workouts_mode_exports_persistent_config_home(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)
    env["RELAY_MODE"] = "upload-workouts"

    result = run_script(env)

    assert result.returncode == 0
    assert (
        tmp_path / "state" / "xdg-config" / "intervalssync-cli" / "config.json"
    ).exists()


def test_upload_workouts_mode_runs_lifecycle_tools(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)
    env["RELAY_MODE"] = "upload-workouts"
    env["WORKOUT_DAYS_AHEAD"] = "7"
    env["WORKOUT_DELETE_GRACE_CYCLES"] = "2"
    env["WORKOUT_LIFECYCLE_FAKE_LOG"] = to_wsl_path(tmp_path / "lifecycle.log")
    env["WORKOUT_LIFECYCLE_COLLECTOR"] = to_wsl_path(
        make_fake_lifecycle_script(tmp_path, "collector")
    )
    env["WORKOUT_EVENT_SNAPSHOTTER"] = to_wsl_path(
        make_fake_lifecycle_script(tmp_path, "snapshotter")
    )
    env["WORKOUT_STATE_RECONCILER"] = to_wsl_path(
        make_fake_lifecycle_script(tmp_path, "reconciler")
    )

    result = run_script(env)

    assert result.returncode == 0, result.stderr
    lifecycle = (tmp_path / "lifecycle.log").read_text(encoding="utf-8").splitlines()
    assert len([line for line in lifecycle if line.startswith("collector ")]) == 2
    assert any(line.startswith("snapshotter ") for line in lifecycle)
    assert any(line.startswith("reconciler ") for line in lifecycle)
    assert all(
        "--scan-id " in line and "--oldest " in line and "--newest " in line
        for line in lifecycle
    )
    assert any("--delete-grace-cycles 2" in line for line in lifecycle)


def test_activity_mode_does_not_run_lifecycle_tools(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)
    env["WORKOUT_LIFECYCLE_FAKE_LOG"] = to_wsl_path(tmp_path / "lifecycle.log")
    env["WORKOUT_LIFECYCLE_COLLECTOR"] = to_wsl_path(
        make_fake_lifecycle_script(tmp_path, "collector")
    )
    env["WORKOUT_EVENT_SNAPSHOTTER"] = to_wsl_path(
        make_fake_lifecycle_script(tmp_path, "snapshotter")
    )
    env["WORKOUT_STATE_RECONCILER"] = to_wsl_path(
        make_fake_lifecycle_script(tmp_path, "reconciler")
    )

    result = run_script(env)

    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "lifecycle.log").exists()


def test_unknown_relay_mode_fails_before_sync_cycle(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)
    env["RELAY_MODE"] = "surprise"
    env["RUN_ONCE"] = "false"
    env["MAX_CYCLES"] = "2"
    env["SYNC_INTERVAL_SECONDS"] = "0"

    result = run_script(env)

    assert result.returncode == 2
    assert "Unknown RELAY_MODE: surprise" in result.stderr
    assert not (tmp_path / "commands.log").exists()


def test_upload_workouts_mode_repeats_until_max_cycles(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)
    env["RELAY_MODE"] = "upload-workouts"
    env["RUN_ONCE"] = "false"
    env["MAX_CYCLES"] = "2"
    env["SYNC_INTERVAL_SECONDS"] = "0"

    result = run_script(env)

    assert result.returncode == 0
    commands = (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()
    workout_commands = [
        line for line in commands if line.startswith("upload-workouts ")
    ]
    assert len(workout_commands) == 2


def test_records_each_workout_cycle_in_sqlite(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)
    env["RELAY_MODE"] = "upload-workouts"
    env["RUN_ONCE"] = "false"
    env["MAX_CYCLES"] = "2"
    env["SYNC_INTERVAL_SECONDS"] = "0"

    result = run_script(env)

    assert result.returncode == 0
    rows = query_sqlite_rows(
        tmp_path / "state" / "relay.db",
        "select mode, status, exit_code, listed, uploaded, skipped, failed from sync_runs order by id",
    )
    mappings = query_sqlite_rows(
        tmp_path / "state" / "relay.db",
        "select intervals_event_id, igpsport_workout_id, last_status from workout_sync_state",
    )
    assert rows == [
        ["upload-workouts", "success", 0, 2, 1, 1, 0],
        ["upload-workouts", "success", 0, 2, 1, 1, 0],
    ]
    assert mappings == [["12345", "67890", "success"]]


def test_records_activity_cycle_in_sqlite(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)

    result = run_script(env)

    assert result.returncode == 0
    rows = query_sqlite_rows(
        tmp_path / "state" / "relay.db",
        "select mode, status, exit_code, listed, uploaded, linked, skipped, failed from sync_runs order by id",
    )
    assert rows == [["sync-activities", "success", 0, 2, 1, 0, 1, 0]]


@pytest.mark.parametrize("activity_type", [None, ""])
def test_missing_activity_type_does_not_pass_activity_type_flag(
    workspace_tmp_path, activity_type
):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)

    if activity_type is not None:
        env["ACTIVITY_TYPE"] = activity_type

    result = run_script(env)

    assert result.returncode == 0
    sync_command = (
        (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()[1]
    )
    assert " --activity-type " not in sync_command


def test_activity_type_env_passes_activity_type_flag(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)
    env["ACTIVITY_TYPE"] = "GravelRide"

    result = run_script(env)

    assert result.returncode == 0
    sync_command = (
        (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()[1]
    )
    assert " --activity-type GravelRide" in sync_command


def test_keep_fit_files_false_omits_keep_files_flag(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)
    env["KEEP_FIT_FILES"] = "false"

    result = run_script(env)

    assert result.returncode == 0
    sync_command = (
        (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()[1]
    )
    assert " --keep-files" not in sync_command


def test_check_only_validates_without_syncing(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)
    env["CHECK_ONLY"] = "true"

    result = run_script(env)

    assert result.returncode == 0
    commands = (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()
    assert len(commands) == 1
    assert commands[0].startswith("check --env-file ")


def test_failed_cycle_continues_to_next_cycle(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path, sync_failures=1)
    env = base_env(tmp_path, bin_dir)
    env["RUN_ONCE"] = "false"
    env["MAX_CYCLES"] = "2"
    env["SYNC_INTERVAL_SECONDS"] = "0"

    result = run_script(env)

    assert result.returncode == 0
    commands = (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()
    sync_commands = [line for line in commands if line.startswith("sync ")]
    assert len(sync_commands) == 2
    assert "Sync failed with exit code 1" in result.stdout


@pytest.mark.parametrize(
    ("relay_mode", "command", "timeout_name"),
    [
        ("sync-activities", "sync", "ACTIVITY_SYNC_TIMEOUT_SECONDS"),
        ("upload-workouts", "upload-workouts", "WORKOUT_SYNC_TIMEOUT_SECONDS"),
        (
            "sync-rider-settings",
            "sync-rider-settings",
            "RIDER_SETTINGS_SYNC_TIMEOUT_SECONDS",
        ),
    ],
)
def test_timed_out_mode_is_terminated_and_next_cycle_succeeds(
    workspace_tmp_path, relay_mode, command, timeout_name
):
    path = workspace_tmp_path
    marker = path / "timed-out-child-terminated"
    env = base_env(
        path,
        make_fake_intervalssync(path, hang_mode=command, hang_cycles=1),
    )
    env.update(
        INTERVALSSYNC_FAKE_TIMEOUT_MARKER=to_wsl_path(marker),
        RUN_ONCE="false",
        MAX_CYCLES="2",
        SYNC_INTERVAL_SECONDS="0",
        RELAY_MODE=relay_mode,
    )
    # The workout budget also includes its lifecycle helpers.
    env[timeout_name] = "3" if relay_mode == "upload-workouts" else "1"
    if relay_mode == "sync-rider-settings":
        env["RIDER_SETTINGS_SYNC_RETRY_SECONDS"] = "1"

    result = run_script(env)

    assert result.returncode == 0, result.stderr
    assert marker.exists()
    assert f"code=operation_timeout mode={relay_mode}" in result.stdout
    commands = (path / "commands.log").read_text(encoding="utf-8").splitlines()
    assert sum(line.startswith(f"{command} ") for line in commands) == 2
    assert query_sqlite_rows(
        path / "state/relay.db",
        "select status, exit_code from sync_runs order by id",
    ) == [["failure", 124], ["success", 0]]
    health = json.loads((path / "health.json").read_text(encoding="utf-8"))
    assert health["status"] == "success"
    assert health["cycle"] == 2


def test_timed_out_mode_writes_failure_health(workspace_tmp_path):
    path = workspace_tmp_path
    env = base_env(
        path,
        make_fake_intervalssync(path, hang_mode="sync", hang_cycles=1),
    )
    env.update(
        INTERVALSSYNC_FAKE_TIMEOUT_MARKER=to_wsl_path(path / "terminated"),
        RELAY_MODE="sync-activities",
        ACTIVITY_SYNC_TIMEOUT_SECONDS="1",
    )

    result = run_script(env)

    assert result.returncode == 1
    health = json.loads((path / "health.json").read_text(encoding="utf-8"))
    assert health["status"] == "failure"
    assert health["stage"] == "upstream"
    assert health["cycle"] == 1
    assert query_sqlite_rows(
        path / "state/relay.db",
        "select status, exit_code from sync_runs",
    ) == [["failure", 124]]


def test_forced_timeout_is_normalized_and_kills_descendants(workspace_tmp_path):
    path = workspace_tmp_path
    heartbeat = path / "descendant-heartbeat"
    pid_file = path / "descendant.pid"
    env = base_env(
        path,
        make_fake_intervalssync(
            path,
            hang_mode="sync",
            hang_cycles=1,
            ignore_timeout_term=True,
            spawn_hanging_descendant=True,
        ),
    )
    env.update(
        INTERVALSSYNC_FAKE_HEARTBEAT_FILE=to_wsl_path(heartbeat),
        INTERVALSSYNC_FAKE_DESCENDANT_PID_FILE=to_wsl_path(pid_file),
        RELAY_MODE="sync-activities",
        ACTIVITY_SYNC_TIMEOUT_SECONDS="1",
    )

    result = run_script(env, timeout=25)

    assert result.returncode == 1
    assert "code=operation_timeout mode=sync-activities" in result.stdout
    assert query_sqlite_rows(
        path / "state/relay.db",
        "select status, exit_code from sync_runs",
    ) == [["failure", 124]]
    descendant_pid = int(pid_file.read_text(encoding="utf-8"))
    stopped = linux_run(
        [
            "bash",
            "-lc",
            (
                "for _ in {1..20}; do "
                f"if [[ ! -r /proc/{descendant_pid}/stat ]] || "
                f"[[ $(awk '{{print $3}}' /proc/{descendant_pid}/stat) == Z ]]; "
                "then exit 0; fi; sleep 0.1; done; exit 1"
            ),
        ],
        check=False,
    )
    assert stopped.returncode == 0
    before = heartbeat.stat().st_size
    linux_run(["sleep", "0.5"])
    assert heartbeat.stat().st_size == before


def test_independent_sigkill_remains_exit_137(workspace_tmp_path):
    path = workspace_tmp_path
    env = base_env(
        path,
        make_fake_intervalssync(
            path,
            hang_mode="sync",
            hang_cycles=1,
            self_sigkill_delay="0.2",
        ),
    )
    env.update(
        RELAY_MODE="sync-activities",
        ACTIVITY_SYNC_TIMEOUT_SECONDS="2",
    )

    result = run_script(env)

    assert result.returncode == 1
    assert "code=operation_timeout" not in result.stdout
    assert query_sqlite_rows(
        path / "state/relay.db",
        "select status, exit_code from sync_runs",
    ) == [["failure", 137]]


def test_workout_lifecycle_helper_uses_shared_operation_deadline(
    workspace_tmp_path,
):
    path = workspace_tmp_path
    helper = path / "slow-workout-collector.sh"
    helper.write_text(
        "#!/usr/bin/env bash\n"
        "trap 'exit 143' TERM\n"
        "sleep 3\n",
        encoding="utf-8",
        newline="\n",
    )
    linux_run(["chmod", "+x", to_wsl_path(helper)])
    env = base_env(path, make_fake_intervalssync(path))
    env.update(
        RELAY_MODE="upload-workouts",
        WORKOUT_SYNC_TIMEOUT_SECONDS="1",
        WORKOUT_LIFECYCLE_COLLECTOR=to_wsl_path(helper),
    )

    result = run_script(env)

    assert result.returncode == 1
    assert "code=operation_timeout mode=upload-workouts" in result.stdout
    commands = (path / "commands.log").read_text(encoding="utf-8").splitlines()
    assert not any(line.startswith("upload-workouts ") for line in commands)
    assert query_sqlite_rows(
        path / "state/relay.db",
        "select status, exit_code from sync_runs",
    ) == [["failure", 124]]


@pytest.mark.parametrize("check_only", ["false", "true"])
def test_failed_check_stops_before_sync(workspace_tmp_path, check_only):
    path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(path, check_exit_code=7)
    env = base_env(path, bin_dir)
    env["CHECK_ONLY"] = check_only
    result = run_script(env)
    assert result.returncode == 2
    assert "exit code 7" in result.stderr
    commands = (path / "commands.log").read_text().splitlines()
    assert len(commands) == 1
    assert commands[0].startswith("check ")


def test_zero_delete_grace_rejected(workspace_tmp_path):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path))
    env["WORKOUT_DELETE_GRACE_CYCLES"] = "0"
    result = run_script(env)
    assert result.returncode == 2
    assert not (path / "commands.log").exists()


@pytest.mark.parametrize(
    "payload",
    [
        "private-sentinel",
        '{"ok":false,"error":"private-sentinel"}',
        '{"ok":true,"source":"private-sentinel"}',
        "[]",
    ],
)
def test_bad_summary_degrades_without_disclosing(workspace_tmp_path, payload):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path))
    env["FAKE_PAYLOAD"] = payload
    env["FAKE_STDERR"] = "private-sentinel"
    result = run_script(env)
    assert "private-sentinel" not in result.stdout + result.stderr
    assert result.returncode == 1


def test_state_writer_failure_degrades_cycle(workspace_tmp_path):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path))
    broken = path / "broken.py"
    broken.write_text("raise RuntimeError('private-sentinel')")
    env["STATE_RECORDER"] = to_wsl_path(broken)
    result = run_script(env)
    assert result.returncode == 1
    assert "private-sentinel" not in result.stdout + result.stderr


@pytest.mark.parametrize(
    "failure", ["FAKE_CALENDAR_FAIL", "FAKE_REMOTE_FAIL", "FAKE_INVALID_REMOTE"]
)
def test_real_lifecycle_failure_preserves_queue(workspace_tmp_path, failure):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path))
    env["RELAY_MODE"] = "upload-workouts"
    assert run_script(env).returncode == 0
    before = query_sqlite_rows(
        path / "state/relay.db", "select * from workout_remote_state"
    )
    env[failure] = "1"
    result = run_script(env)
    assert result.returncode == 1
    assert (
        query_sqlite_rows(path / "state/relay.db", "select * from workout_remote_state")
        == before
    )
    assert len((path / "commands.log").read_text().splitlines()) == 4


def test_real_lifecycle_records_current_confirmation(workspace_tmp_path):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path))
    env["RELAY_MODE"] = "upload-workouts"
    env["RUN_ONCE"] = "false"
    env["MAX_CYCLES"] = "2"
    env["SYNC_INTERVAL_SECONDS"] = "0"
    assert run_script(env).returncode == 0
    assert query_sqlite_rows(
        path / "state/relay.db", "select count(*) from workout_scans"
    ) == [[2]]
    assert query_sqlite_rows(
        path / "state/relay.db", "select desired_action from workout_remote_state"
    ) == [["none"]]
    assert query_sqlite_rows(
        path / "state/relay.db",
        "select s.export_fingerprint=e.export_fingerprint from workout_sync_state s join intervals_workout_events e using(intervals_event_id)",
    ) == [[1]]


def test_skip_marker_stays_advisory(workspace_tmp_path):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path))
    env["RELAY_MODE"] = "upload-workouts"
    env["FAKE_EVENT_NAME"] = "Test [skip-igp]"
    assert run_script(env).returncode == 0
    assert query_sqlite_rows(
        path / "state/relay.db", "select desired_action from workout_remote_state"
    ) == [["hold"]]
    assert any(
        line.startswith("upload-workouts ")
        for line in (path / "commands.log").read_text().splitlines()
    )


def test_wrapper_publishes_complete_and_degraded_health(workspace_tmp_path):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path))
    assert run_script(env).returncode == 0
    first = json.loads((path / "health.json").read_text())
    assert first["status"] == "success"
    assert first["cycle"] == 1
    env["FAKE_PAYLOAD"] = "invalid"
    assert run_script(env).returncode == 1
    second = json.loads((path / "health.json").read_text())
    assert second["status"] == "degraded"
    assert second["session_id"] != first["session_id"]


def test_term_reaches_child_and_removes_capture_files(workspace_tmp_path):
    path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(path)
    env = base_env(path, bin_dir)
    ready, terminated = path / "ready", path / "terminated"
    fake = bin_dir / "intervalssync"
    fake.write_text(
        "#!/usr/bin/env python3\nimport json,sys,signal,time\nfrom pathlib import Path\nif sys.argv[1]=='check':\n print(json.dumps({'ok':True,'source':'igpsport'}));sys.exit(0)\ndef stop(*args):\n Path("
        + repr(bash_path(terminated))
        + ").touch();sys.exit(143)\nsignal.signal(signal.SIGTERM,stop)\nPath("
        + repr(bash_path(ready))
        + ").touch()\nwhile True: time.sleep(0.1)\n",
        newline="\n",
    )
    temp_root = path / "captures"
    temp_root.mkdir()
    launcher = path / "launch.sh"
    launcher.write_text(
        "#!/usr/bin/env bash\nbash "
        + shlex.quote(bash_path(SCRIPT))
        + " > /dev/null 2>&1 &\nchild=$!\ntrap 'kill -TERM $child 2>/dev/null || true' EXIT\nfor i in {1..100}; do [[ -f "
        + shlex.quote(bash_path(ready))
        + " ]] && break; sleep 0.05; done\nkill -TERM $child\nwait $child\nprintf '%s' $?\n",
        newline="\n",
    )
    clean = {
        key: value
        for key, value in env.items()
        if key.startswith("INTERVALSSYNC_")
        or key
        in {
            "PATH",
            "FIT_DOWNLOAD_DIR",
            "STATE_DIR",
            "SQLITE_DB_PATH",
            "RUN_ONCE",
            "RELAY_HEALTH_FILE",
        }
    }
    clean["TMPDIR"] = bash_path(temp_root)
    result = run_bash(launcher, env=clean)
    assert result.stdout == "143", result.stderr
    assert terminated.exists()
    assert list(temp_root.iterdir()) == []


def test_failed_state_writer_does_not_stop_recurring_cycles(workspace_tmp_path):
    path = workspace_tmp_path
    env = base_env(path, make_fake_intervalssync(path))
    broken = path / "broken.py"
    broken.write_text("raise RuntimeError('private-sentinel')", newline="\n")
    env.update(
        STATE_RECORDER=bash_path(broken),
        RUN_ONCE="false",
        MAX_CYCLES="2",
        SYNC_INTERVAL_SECONDS="0",
    )
    result = run_script(env)
    assert result.returncode == 0
    assert "private-sentinel" not in result.stdout + result.stderr
    assert (
        sum(
            line.startswith("sync ")
            for line in (path / "commands.log").read_text().splitlines()
        )
        == 2
    )
    assert result.stdout.count("code=state_write_failed") == 2


def test_coros_export_uses_same_database_and_respects_start_date(workspace_tmp_path):
    env = base_env(workspace_tmp_path, make_fake_intervalssync(workspace_tmp_path))
    today = linux_run(["date", "-u", "+%F"], timeout=5, check=True).stdout.strip()
    env["RELAY_MODES"] = "sync-activities,export-coros-activities"
    env["COROS_EXPORT_START_DATE"] = today
    result = run_script(env)
    assert result.returncode == 0, result.stderr + result.stdout
    command = (workspace_tmp_path / "commands.log").read_text().splitlines()[-1]
    assert command.startswith("export-coros-activities ")
    assert f"--db-path {env['SQLITE_DB_PATH']}" in command
    assert f"--oldest {today} --newest {today}" in command
    assert query_sqlite_rows(
        workspace_tmp_path / "state" / "relay.db",
        "select mode, unsupported from sync_runs order by id",
    ) == [["sync-activities", None], ["export-coros-activities", 1]]


def test_coros_export_publishes_monitoring_snapshot(workspace_tmp_path):
    env = base_env(workspace_tmp_path, make_fake_intervalssync(workspace_tmp_path))
    today = linux_run(["date", "-u", "+%F"], timeout=5, check=True).stdout.strip()
    env["RELAY_MODES"] = "sync-activities,export-coros-activities"
    env["COROS_EXPORT_START_DATE"] = today
    snapshot = workspace_tmp_path / "metrics" / "coros.json"
    snapshot.parent.mkdir()
    env["COROS_METRICS_FILE"] = to_wsl_path(snapshot)

    result = run_script(env)

    assert result.returncode == 0, result.stderr + result.stdout
    metrics = json.loads(snapshot.read_text())
    assert metrics["ok"] is True
    assert metrics["interval"] == 1800
    assert metrics["counts"]["verified"] == 1
    assert metrics["counts"]["unsupported"] == 1
    assert int(stat_mode(snapshot), 8) == 0o644
