# Stateful workout sync implementation plan

> **Historical artifact.** This records the design or implementation reasoning at the time it was written. For supported behavior, start with the public README and current guides.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a stateful recurring sync mode that exports planned Intervals.icu cycling workouts to iGPSPORT every 30 minutes, while preserving the existing activity import loop by default.

**Architecture:** Keep this repo as a thin Dockerized relay around upstream `intervalssync`, but upgrade the pinned upstream dependency to a release that includes `upload-workouts`. The wrapper supports a new `RELAY_MODE=upload-workouts` loop, persists state under `/data/state`, and records each sync attempt in SQLite. Existing `RELAY_MODE=sync-activities` behavior remains the default; optional `ACTIVITY_TYPE` is included as a small compatible enhancement for activity imports.

**Tech Stack:** Bash wrapper, Docker Compose, SQLite via Python standard library, pytest shell-level tests with fake `intervalssync`, upstream `jorge-huxley/intervalssync`.

**Spec:** [`../../research/integration-capability-study.md`](../../research/integration-capability-study.md)

**Historical implementation status:** Completed and verified with the full
pytest suite, shell/Python syntax checks, Compose rendering, and a Docker image
build. Private branch and deployment evidence is intentionally excluded.

## Global Constraints

- Default behavior must remain current activity import: `iGPSPORT Cloud -> Intervals.icu` FIT upload loop.
- Missing or empty `RELAY_MODE` means `sync-activities`.
- `RELAY_MODE=upload-workouts` runs repeatedly unless `RUN_ONCE=true`, using `SYNC_INTERVAL_SECONDS`; production default for this mode should be documented as `1800`.
- `WORKOUT_DAYS_AHEAD` defaults to `7` for workout export.
- SQLite state lives at `SQLITE_DB_PATH`, default `/data/state/relay.db`, with host persistence through `./data/state:/data/state`.
- Upstream `intervalssync` config lives under `XDG_CONFIG_HOME`, default `/data/state/xdg-config`, so its workout mapping config survives container restarts.
- State storage is not a source of secrets. Do not store iGPSPORT password, Intervals API key, bearer tokens, signed FIT URLs, raw FIT contents, or full workout descriptions.
- When upstream workout JSON includes `uploaded_map`, persist each Intervals event id -> iGPSPORT workout id mapping in `workout_sync_state`.
- Upgrade upstream `intervalssync` to `v0.9.3` before adding `RELAY_MODE=upload-workouts`.
- Use upstream `intervalssync upload-workouts` for the actual Intervals.icu -> iGPSPORT write path in this increment.
- Treat `sync-zones` as manual/future only. Do not add a recurring zone sync loop in this cycle.
- Missing or empty `ACTIVITY_TYPE` must preserve current FIT import behavior and must not pass `--activity-type`.
- `ACTIVITY_TYPE` is a global manual override, not road/gravel detection.
- Keep tests offline; use fake `intervalssync` and a temporary SQLite database.

---

## File Structure

- `scripts/sync-loop.sh`: mode dispatcher, command construction, loop behavior, and calls to the state recorder.
- `scripts/record-sync-state.py`: small SQLite writer used by the shell wrapper after each upstream command; records run summaries and workout id mappings.
- `Dockerfile`: pins upstream `intervalssync` at `v0.9.3` and copies both runtime scripts into the image.
- `docker-compose.yml`: persists `./data/state:/data/state`.
- `.env.example`: documents mode, workout interval, workout window, state/config paths, SQLite path, and optional activity type.
- `README.md`: explains activity import, recurring workout export, state database, and why zone sync is not automatic.
- `tests/test_sync_loop.py`: verifies wrapper modes, flags, looping, and default behavior.
- `tests/test_record_sync_state.py`: verifies SQLite schema and sanitized state recording.
- `data/state/.gitkeep`: keeps the state directory in git without committing the database.

---

### Task 1: Upgrade Upstream And Copy Runtime Scripts

**Files:**
- Modify: `Dockerfile`
- Modify: `tests/test_deploy_script.py`

**Interfaces:**
- Consumes: upstream `jorge-huxley/intervalssync` tag `v0.9.3`
- Produces: Docker image with `intervalssync upload-workouts` available
- Produces: Docker image containing `/app/scripts/sync-loop.sh` and `/app/scripts/record-sync-state.py`

- [x] **Step 1: Add failing Dockerfile assertions**

In `tests/test_deploy_script.py`, add:

```python
DOCKERFILE_TEXT = Path("Dockerfile").read_text(encoding="utf-8")


def test_dockerfile_pins_intervalssync_v093():
    assert "ARG INTERVALSSYNC_REF=v0.9.3" in DOCKERFILE_TEXT


def test_dockerfile_copies_state_recorder():
    assert "COPY scripts/record-sync-state.py /app/scripts/record-sync-state.py" in DOCKERFILE_TEXT
```

- [x] **Step 2: Run the new Dockerfile tests and verify they fail**

Run:

```bash
pytest tests/test_deploy_script.py::test_dockerfile_pins_intervalssync_v093 tests/test_deploy_script.py::test_dockerfile_copies_state_recorder -q
```

Expected: fail because the Dockerfile still pins the old commit and does not copy the state recorder.

- [x] **Step 3: Update Dockerfile**

Change:

```dockerfile
ARG INTERVALSSYNC_REF=e959841c96952a03107a8e56e3372235523da1b0
```

to:

```dockerfile
ARG INTERVALSSYNC_REF=v0.9.3
```

Add:

```dockerfile
COPY scripts/record-sync-state.py /app/scripts/record-sync-state.py
```

Keep the existing `COPY scripts/sync-loop.sh /app/scripts/sync-loop.sh`.

- [x] **Step 4: Run Dockerfile tests and verify they pass**

Run:

```bash
pytest tests/test_deploy_script.py::test_dockerfile_pins_intervalssync_v093 tests/test_deploy_script.py::test_dockerfile_copies_state_recorder -q
```

Expected: pass.

### Task 2: Add SQLite State Recorder

**Files:**
- Create: `scripts/record-sync-state.py`
- Create: `tests/test_record_sync_state.py`
- Create: `data/state/.gitkeep`

**Interfaces:**
- Consumes: command-line args `--db PATH --mode MODE --status STATUS --exit-code INT --stdout-json PATH --stderr-log PATH`
- Produces: SQLite tables `sync_runs` and `workout_sync_state`
- Produces: persisted `uploaded_map` entries when upstream workout JSON includes them
- Produces: exit code `0` even when upstream JSON is missing or malformed, as long as the DB write succeeds

- [x] **Step 1: Write the failing schema creation test**

Create `tests/test_record_sync_state.py` with:

```python
import sqlite3
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "record-sync-state.py"


def test_creates_state_tables(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    stdout_json.write_text('{"ok": true, "source": "igpsport", "listed": 2, "uploaded": 1, "skipped": 1, "failed": 0}\\n', encoding="utf-8")
    stderr_log.write_text("progress without secrets\\n", encoding="utf-8")

    result = subprocess.run(
        [
            "python",
            str(SCRIPT),
            "--db",
            str(db_path),
            "--mode",
            "upload-workouts",
            "--status",
            "success",
            "--exit-code",
            "0",
            "--stdout-json",
            str(stdout_json),
            "--stderr-log",
            str(stderr_log),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    with sqlite3.connect(db_path) as conn:
        tables = {
            row[0]
            for row in conn.execute("select name from sqlite_master where type = 'table'")
        }
    assert {"sync_runs", "workout_sync_state"} <= tables
```

- [x] **Step 2: Run the schema test and verify it fails**

Run:

```bash
pytest tests/test_record_sync_state.py::test_creates_state_tables -q
```

Expected: fail because `scripts/record-sync-state.py` does not exist.

- [x] **Step 3: Implement minimal schema creation**

Create `scripts/record-sync-state.py`:

```python
#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        create table if not exists sync_runs (
          id integer primary key autoincrement,
          mode text not null,
          status text not null,
          exit_code integer not null,
          ok integer,
          source text,
          listed integer,
          uploaded integer,
          skipped integer,
          failed integer,
          recorded_at text not null
        )
        """
    )
    conn.execute(
        """
        create table if not exists workout_sync_state (
          intervals_event_id text primary key,
          igpsport_workout_id text,
          content_hash text,
          last_seen_at text not null,
          last_synced_at text,
          last_status text not null,
          last_error text
        )
        """
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--mode", required=True)
    parser.add_argument("--status", required=True, choices=("success", "failure"))
    parser.add_argument("--exit-code", required=True, type=int)
    parser.add_argument("--stdout-json", required=True)
    parser.add_argument("--stderr-log", required=True)
    args = parser.parse_args()

    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    payload = read_json(Path(args.stdout_json))
    now = utc_now()

    with sqlite3.connect(db_path) as conn:
        init_db(conn)
        conn.execute(
            """
            insert into sync_runs (
              mode, status, exit_code, ok, source, listed, uploaded, skipped, failed, recorded_at
            ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                args.mode,
                args.status,
                args.exit_code,
                int(payload["ok"]) if isinstance(payload.get("ok"), bool) else None,
                payload.get("source") if isinstance(payload.get("source"), str) else None,
                payload.get("listed") if isinstance(payload.get("listed"), int) else None,
                payload.get("uploaded") if isinstance(payload.get("uploaded"), int) else None,
                payload.get("skipped") if isinstance(payload.get("skipped"), int) else None,
                payload.get("failed") if isinstance(payload.get("failed"), int) else None,
                now,
            ),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

Create `data/state/.gitkeep` as an empty file.

- [x] **Step 4: Run the schema test and verify it passes**

Run:

```bash
pytest tests/test_record_sync_state.py::test_creates_state_tables -q
```

Expected: pass.

- [x] **Step 5: Add test proving secrets are not stored**

Append:

```python
def test_does_not_store_raw_logs_or_secret_values(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    stdout_json.write_text('{"ok": false, "source": "igpsport", "error": "bad secret-token"}\\n', encoding="utf-8")
    stderr_log.write_text("password=super-secret-password\\n", encoding="utf-8")

    result = subprocess.run(
        [
            "python",
            str(SCRIPT),
            "--db",
            str(db_path),
            "--mode",
            "upload-workouts",
            "--status",
            "failure",
            "--exit-code",
            "1",
            "--stdout-json",
            str(stdout_json),
            "--stderr-log",
            str(stderr_log),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    raw_db = db_path.read_bytes()
    assert b"super-secret-password" not in raw_db
    assert b"secret-token" not in raw_db
```

- [x] **Step 6: Add test proving workout mappings are stored**

Append:

```python
def test_records_uploaded_workout_mapping(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    stdout_json.write_text(
        '{"ok": true, "source": "igpsport", "uploaded_map": {"12345": 67890}}\\n',
        encoding="utf-8",
    )
    stderr_log.write_text("uploaded workout\\n", encoding="utf-8")

    result = subprocess.run(
        [
            "python",
            str(SCRIPT),
            "--db",
            str(db_path),
            "--mode",
            "upload-workouts",
            "--status",
            "success",
            "--exit-code",
            "0",
            "--stdout-json",
            str(stdout_json),
            "--stderr-log",
            str(stderr_log),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "select intervals_event_id, igpsport_workout_id, last_status from workout_sync_state"
        ).fetchall()
    assert rows == [("12345", "67890", "success")]
```

- [x] **Step 7: Update recorder implementation to persist `uploaded_map`**

After inserting into `sync_runs`, add:

```python
        uploaded_map = payload.get("uploaded_map")
        if args.mode == "upload-workouts" and isinstance(uploaded_map, dict):
            for event_id, workout_id in uploaded_map.items():
                conn.execute(
                    """
                    insert into workout_sync_state (
                      intervals_event_id,
                      igpsport_workout_id,
                      last_seen_at,
                      last_synced_at,
                      last_status,
                      last_error
                    ) values (?, ?, ?, ?, ?, ?)
                    on conflict(intervals_event_id) do update set
                      igpsport_workout_id = excluded.igpsport_workout_id,
                      last_seen_at = excluded.last_seen_at,
                      last_synced_at = excluded.last_synced_at,
                      last_status = excluded.last_status,
                      last_error = excluded.last_error
                    """,
                    (
                        str(event_id),
                        str(workout_id),
                        now,
                        now if args.status == "success" else None,
                        args.status,
                        None,
                    ),
                )
```

- [x] **Step 8: Run recorder tests**

Run:

```bash
pytest tests/test_record_sync_state.py -q
```

Expected: all recorder tests pass.

### Task 3: Add Relay Mode Dispatcher And Recurring Workout Export

**Files:**
- Modify: `scripts/sync-loop.sh`
- Modify: `tests/test_sync_loop.py`

**Interfaces:**
- Consumes: env vars `RELAY_MODE`, `WORKOUT_DAYS_AHEAD`, `SYNC_INTERVAL_SECONDS`, `RUN_ONCE`, `MAX_CYCLES`, `STATE_DIR`, `SQLITE_DB_PATH`
- Produces: default command `intervalssync sync ...`
- Produces: workout command `intervalssync upload-workouts --env-file "$UPSTREAM_ENV_FILE" --json --workout-days-ahead "$WORKOUT_DAYS_AHEAD"`
- Produces: one SQLite `sync_runs` row after each activity or workout cycle

- [x] **Step 1: Extend fake `intervalssync` to support `upload-workouts`**

In `tests/test_sync_loop.py`, update `make_fake_intervalssync` so the fake handles:

```bash
if [[ "$1" == "upload-workouts" ]]; then
  count_file="${INTERVALSSYNC_FAKE_COUNT_FILE}"
  count=0
  if [[ -f "$count_file" ]]; then
    count="$(cat "$count_file")"
  fi
  count=$((count + 1))
  echo "$count" > "$count_file"
  printf '{"ok": true, "source": "igpsport", "listed": 2, "uploaded": 1, "skipped": 1, "failed": 0}\n'
  exit 0
fi
```

- [x] **Step 2: Export new env vars in the test harness**

In `run_script`, include these keys in the exported allow-list:

```python
"RELAY_MODE",
"WORKOUT_DAYS_AHEAD",
"STATE_DIR",
"SQLITE_DB_PATH",
"ACTIVITY_TYPE",
```

In `base_env`, add:

```python
"STATE_DIR": to_wsl_path(tmp_path / "state"),
"SQLITE_DB_PATH": to_wsl_path(tmp_path / "state" / "relay.db"),
```

- [x] **Step 3: Write failing test for default mode compatibility**

Add:

```python
def test_default_relay_mode_runs_activity_sync(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)

    result = run_script(env)

    assert result.returncode == 0
    commands = (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()
    assert commands[1].startswith("sync --env-file ")
    assert not any(line.startswith("upload-workouts ") for line in commands)
```

Expected after red run: this may already pass. Keep it as regression coverage.

- [x] **Step 4: Write failing test for one-shot workout export command**

Add:

```python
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
```

- [x] **Step 5: Write failing test for recurring workout export**

Add:

```python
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
    workout_commands = [line for line in commands if line.startswith("upload-workouts ")]
    assert len(workout_commands) == 2
```

- [x] **Step 6: Write failing test for SQLite run recording**

Add imports:

```python
import sqlite3
```

Add:

```python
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
    with sqlite3.connect(tmp_path / "relay.db") as conn:
        rows = conn.execute(
            "select mode, status, exit_code, listed, uploaded, skipped, failed from sync_runs order by id"
        ).fetchall()
    assert rows == [
        ("upload-workouts", "success", 0, 2, 1, 1, 0),
        ("upload-workouts", "success", 0, 2, 1, 1, 0),
    ]
```

- [x] **Step 7: Run focused sync-loop tests and verify the new ones fail**

Run:

```bash
pytest tests/test_sync_loop.py::test_upload_workouts_mode_runs_workout_export_once tests/test_sync_loop.py::test_upload_workouts_mode_repeats_until_max_cycles tests/test_sync_loop.py::test_records_each_workout_cycle_in_sqlite -q
```

Expected: fail because `RELAY_MODE=upload-workouts` and state recording are not implemented.

- [x] **Step 8: Implement mode defaults and command functions**

In `main()`, add:

```bash
RELAY_MODE="${RELAY_MODE:-sync-activities}"
WORKOUT_DAYS_AHEAD="${WORKOUT_DAYS_AHEAD:-7}"
SQLITE_DB_PATH="${SQLITE_DB_PATH:-/data/state/relay.db}"
STATE_DIR="${STATE_DIR:-/data/state}"
ACTIVITY_TYPE="${ACTIVITY_TYPE:-}"
```

Validate `WORKOUT_DAYS_AHEAD` with `validate_positive_int`.

Extract or add a `run_workout_cycle()` next to `run_sync_cycle()`:

```bash
run_workout_cycle() {
  local cycle="$1"
  local started
  local stdout_file
  local stderr_file
  local status
  started="$(date +%s)"
  stdout_file="$(mktemp)"
  stderr_file="$(mktemp)"

  local cmd=(
    intervalssync upload-workouts
    --env-file "$UPSTREAM_ENV_FILE"
    --json
    --workout-days-ahead "$WORKOUT_DAYS_AHEAD"
  )

  log "Workout cycle $cycle started"
  if "${cmd[@]}" >"$stdout_file" 2>"$stderr_file"; then
    status=0
  else
    status=$?
  fi

  log_file_lines "upstream: " "$stderr_file"
  summarize_json "$stdout_file" | while IFS= read -r line; do log "$line"; done
  record_sync_state "upload-workouts" "$status" "$stdout_file" "$stderr_file"

  local duration=$(( "$(date +%s)" - started ))
  if [[ "$status" -eq 0 ]]; then
    log "Workout cycle $cycle finished in ${duration}s"
  else
    log "Workout sync failed with exit code $status after ${duration}s"
  fi

  rm -f "$stdout_file" "$stderr_file"
  return "$status"
}
```

Add `record_sync_state()`:

```bash
record_sync_state() {
  local mode="$1"
  local status_code="$2"
  local stdout_file="$3"
  local stderr_file="$4"
  local status_label="success"
  if [[ "$status_code" -ne 0 ]]; then
    status_label="failure"
  fi
  python3 "$STATE_RECORDER" \
    --db "$SQLITE_DB_PATH" \
    --mode "$mode" \
    --status "$status_label" \
    --exit-code "$status_code" \
    --stdout-json "$stdout_file" \
    --stderr-log "$stderr_file" \
    --upstream-config "$UPSTREAM_CONFIG_FILE" || log "Could not record sync state"
}
```

For local tests, `/app/scripts/record-sync-state.py` will not exist. Use a script path default:

```bash
STATE_RECORDER="${STATE_RECORDER:-/app/scripts/record-sync-state.py}"
if [[ ! -f "$STATE_RECORDER" ]]; then
  STATE_RECORDER="./scripts/record-sync-state.py"
fi
```

Then call `python3 "$STATE_RECORDER"`. Also export `XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$STATE_DIR/xdg-config}"` and set `UPSTREAM_CONFIG_FILE="$XDG_CONFIG_HOME/intervalssync-cli/config.json"` before running upstream commands.

In `run_sync_cycle()`, call the same recorder after `summarize_json` and before deleting temp files:

```bash
record_sync_state "sync-activities" "$status" "$stdout_file" "$stderr_file"
```

- [x] **Step 9: Dispatch the selected cycle in the loop**

Replace the direct `run_sync_cycle "$cycle"` call with:

```bash
case "$RELAY_MODE" in
  sync-activities)
    run_sync_cycle "$cycle"
    ;;
  upload-workouts)
    run_workout_cycle "$cycle"
    ;;
  *)
    error "Unknown RELAY_MODE: $RELAY_MODE"
    exit 2
    ;;
esac
cycle_status=$?
```

Preserve the existing `RUN_ONCE`, `MAX_CYCLES`, sleep, and retry behavior.

- [x] **Step 10: Run focused tests and verify they pass**

Run:

```bash
pytest tests/test_sync_loop.py::test_upload_workouts_mode_runs_workout_export_once tests/test_sync_loop.py::test_upload_workouts_mode_repeats_until_max_cycles tests/test_sync_loop.py::test_records_each_workout_cycle_in_sqlite -q
```

Expected: pass.

### Task 4: Preserve Optional Activity Type For Activity Imports

**Files:**
- Modify: `scripts/sync-loop.sh`
- Modify: `tests/test_sync_loop.py`

**Interfaces:**
- Consumes: `ACTIVITY_TYPE` from environment
- Produces: `intervalssync sync ... --activity-type "$ACTIVITY_TYPE"` only when `ACTIVITY_TYPE` is non-empty

- [x] **Step 1: Add test for unset activity type**

Add:

```python
def test_missing_activity_type_does_not_pass_activity_type_flag(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)

    result = run_script(env)

    assert result.returncode == 0
    sync_command = (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()[1]
    assert " --activity-type " not in sync_command
```

- [x] **Step 2: Add test for configured activity type**

Add:

```python
def test_activity_type_env_passes_activity_type_flag(workspace_tmp_path):
    tmp_path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(tmp_path)
    env = base_env(tmp_path, bin_dir)
    env["ACTIVITY_TYPE"] = "GravelRide"

    result = run_script(env)

    assert result.returncode == 0
    sync_command = (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()[1]
    assert " --activity-type GravelRide" in sync_command
```

- [x] **Step 3: Run activity type tests and verify the configured case fails**

Run:

```bash
pytest tests/test_sync_loop.py::test_missing_activity_type_does_not_pass_activity_type_flag tests/test_sync_loop.py::test_activity_type_env_passes_activity_type_flag -q
```

Expected: configured case fails until the wrapper appends the flag.

- [x] **Step 4: Append flag in `run_sync_cycle()` only when configured**

After the base sync command is built, add:

```bash
if [[ -n "$ACTIVITY_TYPE" ]]; then
  cmd+=(--activity-type "$ACTIVITY_TYPE")
fi
```

- [x] **Step 5: Run activity type tests and verify they pass**

Run:

```bash
pytest tests/test_sync_loop.py::test_missing_activity_type_does_not_pass_activity_type_flag tests/test_sync_loop.py::test_activity_type_env_passes_activity_type_flag -q
```

Expected: pass.

### Task 5: Persist State Directory In Compose

**Files:**
- Modify: `docker-compose.yml`
- Modify: `tests/test_deploy_script.py`

**Interfaces:**
- Consumes: wrapper default `SQLITE_DB_PATH=/data/state/relay.db`
- Produces: host volume `./data/state:/data/state`

- [x] **Step 1: Add failing Compose test**

In `tests/test_deploy_script.py`, add:

```python
def test_compose_persists_sqlite_state():
    assert "./data/state:/data/state" in COMPOSE_TEXT
```

- [x] **Step 2: Run the new test and verify it fails**

Run:

```bash
pytest tests/test_deploy_script.py::test_compose_persists_sqlite_state -q
```

Expected: fail because the state volume is not present.

- [x] **Step 3: Add state volume**

In `docker-compose.yml`, under `volumes`, add:

```yaml
      - ./data/state:/data/state
```

- [x] **Step 4: Run the Compose tests**

Run:

```bash
pytest tests/test_deploy_script.py -q
```

Expected: all deploy/Compose tests pass.

### Task 6: Document Recurring Workout Export And State

**Files:**
- Modify: `.env.example`
- Modify: `README.md`

**Interfaces:**
- Consumes: env vars `RELAY_MODE`, `WORKOUT_DAYS_AHEAD`, `SYNC_INTERVAL_SECONDS`, `STATE_DIR`, `SQLITE_DB_PATH`, `ACTIVITY_TYPE`
- Produces: docs that clearly describe default activity import, recurring workout export, SQLite state, and zone-sync non-goal

- [x] **Step 1: Update `.env.example`**

Add under relay behavior:

```bash
# sync-activities keeps current behavior. upload-workouts exports planned
# Intervals.icu workouts to iGPSPORT custom workouts.
RELAY_MODE=sync-activities

# For RELAY_MODE=upload-workouts, scan today through N days ahead.
WORKOUT_DAYS_AHEAD=7

# For recurring workout export every 30 minutes, use SYNC_INTERVAL_SECONDS=1800.
# The default activity import interval can stay lower, such as 600.

# Local sync state. Do not commit relay.db or upstream config files.
STATE_DIR=/data/state
SQLITE_DB_PATH=/data/state/relay.db

# Optional: set all uploaded activities to one Intervals.icu cycling type.
# Leave empty/unset to preserve FIT import behavior.
# Examples: Ride, MountainBikeRide, GravelRide, VirtualRide
# ACTIVITY_TYPE=
```

- [x] **Step 2: Update README scope statement**

Change the introduction from "This project intentionally does not implement ... workout upload ..." to explain the new scope:

```markdown
This project implements iGPSPORT activity import to Intervals.icu and optional Intervals.icu planned-workout export to iGPSPORT. It intentionally does not implement Strava, RestOrTrain, Bryton, automatic zone sync, a UI, or any other connector.
```

- [x] **Step 3: Add workout export section**

Add this section:

````markdown
## Planned Workout Export

To export upcoming Intervals.icu planned workouts to iGPSPORT custom workouts every 30 minutes:

```bash
RELAY_MODE=upload-workouts
WORKOUT_DAYS_AHEAD=7
SYNC_INTERVAL_SECONDS=1800
```

Run once:

```bash
docker compose --env-file relay.env run --rm -e RELAY_MODE=upload-workouts -e RUN_ONCE=true relay
```

The relay stores sync run history in SQLite at `/data/state/relay.db`, persisted on the host at `./data/state/relay.db`. It also stores upstream `intervalssync` config under `/data/state/xdg-config`, so Intervals event id to iGPSPORT workout id mappings survive container restarts.
````

- [x] **Step 4: Add zone sync explanation**

Add:

```markdown
## Zone Sync

Upstream `intervalssync` can copy Intervals.icu Ride FTP, heart-rate thresholds, weight, and zones into the iGPSPORT profile with `sync-zones --sport Ride`. This project does not run zone sync automatically because it mutates profile settings. Keep it as a separate manual operation until explicitly implemented.
```

- [x] **Step 5: Add optional activity type note**

Add:

```markdown
`ACTIVITY_TYPE` is a global override. Use it only if every uploaded iGPSPORT ride should receive the same Intervals.icu type. If you mix road and gravel rides, leave it unset and classify special rides in Intervals.icu manually.
```

- [x] **Step 6: Validate Compose config**

Run:

```bash
ENV_FILE=.env.example docker compose --env-file .env.example config
```

Expected: config renders successfully.

### Task 7: Final Verification

**Files:**
- No new files

**Interfaces:**
- Consumes: completed code, tests, Compose, and docs
- Produces: verification evidence for handoff

- [x] **Step 1: Run recorder tests**

Run:

```bash
pytest tests/test_record_sync_state.py -q
```

Expected: all recorder tests pass.

- [x] **Step 2: Run wrapper tests**

Run:

```bash
pytest tests/test_sync_loop.py -q
```

Expected: all wrapper tests pass.

- [x] **Step 3: Run full test suite**

Run:

```bash
pytest -q
```

Expected: all tests pass.

- [x] **Step 4: Validate Compose**

Run:

```bash
ENV_FILE=.env.example docker compose --env-file .env.example config
```

Expected: exit code 0.

- [x] **Step 5: Build Docker image**

Run:

```bash
ENV_FILE=.env.example docker compose --env-file .env.example build
```

Expected: exit code 0.

- [x] **Step 6: Final behavior summary**

Report:

- Default `RELAY_MODE` still imports iGPSPORT FIT activities into Intervals.icu.
- `RELAY_MODE=upload-workouts` exports Intervals planned workouts to iGPSPORT and can run every 30 minutes with `SYNC_INTERVAL_SECONDS=1800`.
- SQLite records sync run summaries at `/data/state/relay.db`.
- Upstream workout mapping config persists under `/data/state/xdg-config`.
- `ACTIVITY_TYPE` remains optional and unset keeps current FIT import behavior.
- `sync-zones --sport Ride` is documented as manual/future, not part of the automatic relay loop.

## Out Of Scope For This Increment

- Official iGPSPORT OAuth/Open Platform integration.
- Road/gravel auto-detection.
- iGPSPORT-side ride type selection.
- Intervals.icu tag sync.
- Intervals.icu comments/messages sync.
- Automatic recurring zone/profile sync.
- Bryton support.
