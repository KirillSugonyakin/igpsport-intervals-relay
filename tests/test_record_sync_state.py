import sys
import sqlite3
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "record-sync-state.py"


def run_recorder(
    db_path: Path,
    stdout_json: Path,
    stderr_log: Path,
    *,
    mode: str = "upload-workouts",
    status: str = "success",
    exit_code: int = 0,
    upstream_config: Path | None = None,
    scan_id: str | None = None,
    mappings_only: bool = False,
) -> subprocess.CompletedProcess[str]:
    args = [
        sys.executable,
        str(SCRIPT),
        "--db",
        str(db_path),
        "--mode",
        mode,
        "--status",
        status,
        "--exit-code",
        str(exit_code),
        "--stdout-json",
        str(stdout_json),
        "--stderr-log",
        str(stderr_log),
    ]
    if upstream_config is not None:
        args.extend(["--upstream-config", str(upstream_config)])
    if scan_id is not None:
        args.extend(["--scan-id", scan_id])
    if mappings_only:
        args.append("--mappings-only")
    return subprocess.run(
        args,
        text=True,
        capture_output=True,
        check=False,
    )


def test_creates_state_tables(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    stdout_json.write_text(
        '{"ok": true, "source": "igpsport", "listed": 2, "uploaded": 1, "skipped": 1, "failed": 0}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("progress without secrets\n", encoding="utf-8")

    result = run_recorder(db_path, stdout_json, stderr_log)

    assert result.returncode == 0
    with sqlite3.connect(db_path) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "select name from sqlite_master where type = 'table'"
            )
        }
    assert {"sync_runs", "workout_sync_state"} <= tables


def test_mappings_only_primes_workout_state_without_recording_run(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    stdout_json.write_text(
        '{"ok": true, "source": "igpsport", "uploaded_map": {"12345": 67890}}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("", encoding="utf-8")

    result = run_recorder(
        db_path,
        stdout_json,
        stderr_log,
        mappings_only=True,
    )

    assert result.returncode == 0, result.stderr
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("select count(*) from sync_runs").fetchone() == (0,)
        assert conn.execute(
            "select intervals_event_id,igpsport_workout_id from workout_sync_state"
        ).fetchall() == [("12345", "67890")]


def test_does_not_store_raw_logs_or_secret_values(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    stdout_json.write_text(
        '{"ok": false, "source": "igpsport", "error": "bad secret-token"}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("password=super-secret-password\n", encoding="utf-8")

    result = run_recorder(
        db_path,
        stdout_json,
        stderr_log,
        status="failure",
        exit_code=1,
    )

    assert result.returncode == 0
    raw_db = db_path.read_bytes()
    assert b"super-secret-password" not in raw_db
    assert b"secret-token" not in raw_db


def test_records_linked_counter_without_activity_map(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    stdout_json.write_text(
        '{"ok": true, "source": "igpsport", "listed": 10, "downloaded": 1, '
        '"uploaded": 0, "linked": 1, "skipped": 9, "failed": 0, '
        '"activity_map": {"private-activity-id": "private-external-id"}}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("activity sync complete\n", encoding="utf-8")

    result = run_recorder(
        db_path,
        stdout_json,
        stderr_log,
        mode="sync-activities",
    )

    assert result.returncode == 0
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "select listed,downloaded,uploaded,linked,skipped,failed from sync_runs"
        ).fetchone()
    assert row == (10, 1, 0, 1, 9, 0)
    raw_db = db_path.read_bytes()
    assert b"private-activity-id" not in raw_db
    assert b"private-external-id" not in raw_db


def test_records_workout_contract_failure_counters(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    stdout_json.write_text(
        '{"ok":false,"source":"igpsport","unsupported":1,'
        '"verification_failed":2,"failed":3}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("", encoding="utf-8")

    result = run_recorder(db_path, stdout_json, stderr_log, status="failure", exit_code=1)

    assert result.returncode == 0
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "select unsupported,verification_failed,failed from sync_runs"
        ).fetchone()
    assert row == (1, 2, 3)


def test_records_only_sanitized_rider_counters(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    stdout_json.write_text(
        '{"ok":true,"source":"igpsport","selected":10,"updated":2,'
        '"verified":2,"unchanged":7,"source_missing":1,"failed":0,'
        '"field_statuses":{"ftp":"verified"},'
        '"source_values":{"private-field":"private-value"}}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("private-progress-value\n", encoding="utf-8")

    result = run_recorder(
        db_path,
        stdout_json,
        stderr_log,
        mode="sync-rider-settings",
    )

    assert result.returncode == 0
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "select selected,updated,verified,unchanged,source_missing,failed "
            "from sync_runs"
        ).fetchone()
    assert row == (10, 2, 2, 7, 1, 0)
    raw_db = db_path.read_bytes()
    assert b"private-field" not in raw_db
    assert b"private-value" not in raw_db
    assert b"private-progress-value" not in raw_db


def test_omitted_linked_counter_is_stored_as_null(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    stdout_json.write_text(
        '{"ok": true, "source": "igpsport", "uploaded": 0}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("workout sync complete\n", encoding="utf-8")

    result = run_recorder(db_path, stdout_json, stderr_log)

    assert result.returncode == 0
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("select linked from sync_runs").fetchone()
    assert row == (None,)


def test_records_uploaded_workout_mapping(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    stdout_json.write_text(
        '{"ok": true, "source": "igpsport", "uploaded_map": {"12345": 67890}}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("uploaded workout\n", encoding="utf-8")

    result = run_recorder(db_path, stdout_json, stderr_log)

    assert result.returncode == 0
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "select intervals_event_id, igpsport_workout_id, last_status from workout_sync_state"
        ).fetchall()
    assert rows == [("12345", "67890", "success")]


def test_records_uploaded_workout_mapping_from_upstream_config(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    upstream_config = tmp_path / "config.json"
    stdout_json.write_text(
        '{"ok": true, "source": "igpsport", "listed": 1, "uploaded": 1}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("uploaded workout\n", encoding="utf-8")
    upstream_config.write_text(
        '{"uploaded_workouts": {"event-1": 98765}, "download_dir": "/tmp/downloads"}\n',
        encoding="utf-8",
    )

    result = run_recorder(
        db_path,
        stdout_json,
        stderr_log,
        upstream_config=upstream_config,
    )

    assert result.returncode == 0
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("""
            select intervals_event_id, igpsport_workout_id, last_status, last_synced_at
            from workout_sync_state
            """).fetchall()
    assert rows == [("event-1", "98765", "known_mapping", None)]


def test_records_synced_mapping_counters_and_hashed_identity(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    upstream_config = tmp_path / "config.json"
    stdout_json.write_text(
        '{"ok":true,"source":"igpsport","listed":1,"uploaded":0,'
        '"updated":1,"recreated":0,"skipped":0,"failed":0,"conflicted":0,'
        '"description_truncated":1,"synced_map":{"event-2":222}}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("updated workout\n", encoding="utf-8")
    upstream_config.write_text(
        '{"uploaded_workouts":{"event-2":222},"workout_records":{'
        '"source-hash":{"event_id":"event-2","remote_id":222,'
        '"source_key":"' + "a" * 64 + '","slot_key":"' + "b" * 64 + '",'
        '"export_fingerprint":"' + "c" * 64 + '",'
        '"start_date_local":"2026-09-10"}}}\n',
        encoding="utf-8",
    )

    result = run_recorder(
        db_path, stdout_json, stderr_log, upstream_config=upstream_config
    )
    assert result.returncode == 0
    with sqlite3.connect(db_path) as conn:
        counters = conn.execute(
            "select updated,recreated,conflicted,description_truncated from sync_runs"
        ).fetchone()
        mapping = conn.execute(
            """select intervals_event_id,igpsport_workout_id,source_identity_hash,
                      fallback_slot_hash,export_fingerprint,
                      upstream_export_fingerprint,last_status
               from workout_sync_state"""
        ).fetchone()
    assert counters == (1, 0, 0, 1)
    assert mapping == (
        "event-2", "222", "a" * 64, "b" * 64, None, "c" * 64, "success"
    )


def test_upstream_fingerprint_does_not_replace_relay_observation_fingerprint(tmp_path):
    import relay_state

    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    upstream_config = tmp_path / "config.json"
    with sqlite3.connect(db_path) as conn:
        relay_state.init_db(conn)
        conn.execute(
            """insert into intervals_workout_events (
                 intervals_event_id,name,activity_type,start_date_local,
                 workout_doc_hash,marker,observed_status,first_seen_at,last_seen_at,
                 last_changed_at,last_observed_scan_id,missing_scan_count,
                 export_fingerprint
               ) values ('event-3','Workout','Ride','2026-09-10',?,'none',
                 'planned','t','t','t','scan-1',0,?)""",
            ("doc-hash", "v1:" + "d" * 64),
        )
    stdout_json.write_text(
        '{"ok":true,"source":"igpsport","updated":1,"failed":0,'
        '"synced_map":{"event-3":333}}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("updated workout\n", encoding="utf-8")
    upstream_config.write_text(
        '{"uploaded_workouts":{"event-3":333},"workout_records":{"record":{'
        '"event_id":"event-3","remote_id":333,"source_key":"' + "a" * 64
        + '","slot_key":"' + "b" * 64 + '","export_fingerprint":"'
        + "c" * 64 + '"}}}\n',
        encoding="utf-8",
    )

    result = run_recorder(
        db_path,
        stdout_json,
        stderr_log,
        upstream_config=upstream_config,
        scan_id="scan-1",
    )
    assert result.returncode == 0
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            """select export_fingerprint,upstream_export_fingerprint
               from workout_sync_state where intervals_event_id='event-3'"""
        ).fetchone()
    assert row == ("v1:" + "d" * 64, "c" * 64)


def test_successful_unchanged_cycle_confirms_authoritative_record(tmp_path):
    import relay_state

    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    upstream_config = tmp_path / "config.json"
    with sqlite3.connect(db_path) as conn:
        relay_state.init_db(conn)
        conn.execute(
            """insert into intervals_workout_events (
                 intervals_event_id,name,activity_type,start_date_local,
                 workout_doc_hash,marker,observed_status,first_seen_at,last_seen_at,
                 last_changed_at,last_observed_scan_id,missing_scan_count,
                 export_fingerprint
               ) values ('event-4','Workout','Ride','2026-09-10',?,'none',
                 'planned','t','t','t','scan-2',0,?)""",
            ("doc-hash", "v1:" + "e" * 64),
        )
    stdout_json.write_text(
        '{"ok":true,"source":"igpsport","listed":1,"uploaded":0,'
        '"updated":0,"recreated":0,"skipped":1,"failed":0,'
        '"conflicted":0,"synced_map":{}}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("unchanged workout\n", encoding="utf-8")
    upstream_config.write_text(
        '{"uploaded_workouts":{"event-4":444},"workout_records":{"record":{'
        '"event_id":"event-4","remote_id":444,"source_key":"' + "a" * 64
        + '","slot_key":"' + "b" * 64 + '","export_fingerprint":"'
        + "f" * 64 + '"}}}\n',
        encoding="utf-8",
    )

    result = run_recorder(
        db_path,
        stdout_json,
        stderr_log,
        upstream_config=upstream_config,
        scan_id="scan-2",
    )
    assert result.returncode == 0
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            """select export_fingerprint,upstream_export_fingerprint,
                      last_synced_at,last_status
               from workout_sync_state where intervals_event_id='event-4'"""
        ).fetchone()
    assert row[0:2] == ("v1:" + "e" * 64, "f" * 64)
    assert row[2] is not None
    assert row[3] == "success"


def test_upstream_config_does_not_refresh_stale_sync_timestamp(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    upstream_config = tmp_path / "config.json"
    stdout_json.write_text(
        '{"ok": true, "source": "igpsport", "listed": 4, "uploaded": 0, "skipped": 4, "failed": 0}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("skipped known workouts\n", encoding="utf-8")
    upstream_config.write_text(
        '{"uploaded_workouts": {"134467560": 289504}}\n',
        encoding="utf-8",
    )

    result = run_recorder(
        db_path,
        stdout_json,
        stderr_log,
        upstream_config=upstream_config,
    )

    assert result.returncode == 0
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("""
            select intervals_event_id, igpsport_workout_id, last_status, last_synced_at
            from workout_sync_state
            where intervals_event_id = '134467560'
            """).fetchone()
    assert row == ("134467560", "289504", "known_mapping", None)


def test_records_run_with_malformed_json(tmp_path):
    db_path = tmp_path / "relay.db"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    stdout_json.write_text("not json\n", encoding="utf-8")
    stderr_log.write_text("upstream emitted malformed output\n", encoding="utf-8")

    result = run_recorder(
        db_path,
        stdout_json,
        stderr_log,
        status="failure",
        exit_code=1,
    )

    assert result.returncode == 0
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "select mode, status, exit_code, ok, source, listed, uploaded, skipped, failed from sync_runs"
        ).fetchall()
    assert rows == [
        ("upload-workouts", "failure", 1, None, None, None, None, None, None)
    ]


def load_recorder():
    import importlib.util

    spec = importlib.util.spec_from_file_location("recorder", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_failed_upload_preserves_previous_confirmation():
    module = load_recorder()
    with sqlite3.connect(":memory:") as conn:
        module.init_db(conn)
        module.record_uploaded_map(
            conn,
            mode="upload-workouts",
            status="success",
            payload={"ok": True, "uploaded_map": {"1": 10}},
            recorded_at="2026-09-08T10:00:00Z",
        )
        module.record_uploaded_map(
            conn,
            mode="upload-workouts",
            status="failure",
            payload={"ok": True, "uploaded_map": {"1": 10}},
            recorded_at="2026-09-08T11:00:00Z",
        )
        assert conn.execute(
            "select last_synced_at from workout_sync_state"
        ).fetchone() == ("2026-09-08T10:00:00Z",)


def test_partial_failure_confirms_only_readback_verified_mappings():
    module = load_recorder()
    with sqlite3.connect(":memory:") as conn:
        module.init_db(conn)
        module.record_uploaded_map(
            conn,
            mode="upload-workouts",
            status="failure",
            payload={"ok": False, "failed": 1, "synced_map": {"2": 20}},
            recorded_at="2026-10-14T10:00:00Z",
        )
        assert conn.execute(
            "select intervals_event_id,igpsport_workout_id,last_status,last_synced_at "
            "from workout_sync_state"
        ).fetchall() == [("2", "20", "success", "2026-10-14T10:00:00Z")]


def test_changed_backfill_clears_old_confirmation():
    module = load_recorder()
    with sqlite3.connect(":memory:") as conn:
        module.init_db(conn)
        module.record_uploaded_map(
            conn,
            mode="upload-workouts",
            status="success",
            payload={"ok": True, "uploaded_map": {"1": 10}},
            recorded_at="2026-09-08T10:00:00Z",
        )
        module.record_known_mappings(
            conn,
            mode="upload-workouts",
            payload={"uploaded_map": {"1": 20}},
            recorded_at="2026-09-08T11:00:00Z",
        )
        assert conn.execute(
            "select igpsport_workout_id,last_synced_at,last_status from workout_sync_state"
        ).fetchone() == ("20", None, "known_mapping")


def test_current_upload_wins_over_conflicting_config(tmp_path):
    out, err, config = (tmp_path / n for n in ("out.json", "err.txt", "config.json"))
    out.write_text('{"ok":true,"uploaded_map":{"1":20}}')
    err.write_text("")
    config.write_text('{"uploaded_workouts":{"1":10}}')
    db = tmp_path / "state.db"
    result = run_recorder(db, out, err, upstream_config=config)
    assert result.returncode == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute(
            "select igpsport_workout_id from workout_sync_state"
        ).fetchone() == ("20",)


def test_malformed_ok_cannot_establish_confirmation():
    module = load_recorder()
    for invalid in (None, "false", 1, True):
        with sqlite3.connect(":memory:") as conn:
            module.init_db(conn)
            payload = {"ok": invalid, "uploaded_map": {"1": 10}}
            if invalid is True:
                payload["uploaded"] = "invalid"
            module.record_uploaded_map(
                conn,
                mode="upload-workouts",
                status="success",
                payload=payload,
                recorded_at="2026-09-08T10:00:00Z",
            )
            assert conn.execute(
                "select last_synced_at from workout_sync_state"
            ).fetchone() == (None,)


def test_stale_snapshot_does_not_confirm_fingerprint():
    module = load_recorder()
    with sqlite3.connect(":memory:") as conn:
        module.init_db(conn)
        conn.execute(
            "insert into intervals_workout_events (intervals_event_id,name,activity_type,marker,observed_status,first_seen_at,last_seen_at,last_changed_at,last_observed_scan_id,export_fingerprint) values ('1','Synthetic','Ride','none','planned','old','old','old','old-scan','v1:old')"
        )
        module.record_uploaded_map(
            conn,
            mode="upload-workouts",
            status="success",
            payload={"ok": True, "uploaded_map": {"1": 10}},
            recorded_at="2026-09-08T10:00:00Z",
            scan_id="new-scan",
        )
        assert conn.execute(
            "select last_synced_at,export_fingerprint from workout_sync_state"
        ).fetchone() == ("2026-09-08T10:00:00Z", None)
