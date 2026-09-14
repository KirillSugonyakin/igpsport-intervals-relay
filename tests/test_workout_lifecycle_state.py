import sys
from relay_observations import make_observation, normalize_event
import json
import sqlite3
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORDER = ROOT / "scripts" / "record-sync-state.py"
SNAPSHOTTER = ROOT / "scripts" / "snapshot-workout-events.py"
RECONCILER = ROOT / "scripts" / "reconcile-workout-state.py"


def run_recorder(db_path: Path, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    stdout_json.write_text(
        '{"ok": true, "source": "igpsport", "listed": 0, "uploaded": 0, "skipped": 0, "failed": 0}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("progress\n", encoding="utf-8")
    return subprocess.run(
        [
            sys.executable,
            str(RECORDER),
            "--scan-id",
            "2026-09-07T21:30:00Z",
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


def table_names(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as conn:
        return {
            row[0]
            for row in conn.execute(
                "select name from sqlite_master where type = 'table'"
            )
        }


def test_creates_lifecycle_tables(tmp_path):
    db_path = tmp_path / "relay.db"

    result = run_recorder(db_path, tmp_path)

    assert result.returncode == 0
    assert {
        "sync_runs",
        "workout_sync_state",
        "intervals_workout_events",
        "workout_remote_state",
    } <= table_names(db_path)


def run_snapshotter(
    db_path: Path,
    events_path: Path,
    *,
    observed_at: str = "2026-09-07T21:30:00Z",
) -> subprocess.CompletedProcess[str]:
    raw = json.loads(events_path.read_text())
    events_path.write_text(
        json.dumps(
            make_observation(
                [normalize_event(e) for e in raw],
                scan_id=observed_at,
                oldest="2026-09-07",
                newest="2026-09-13",
                observed_at=observed_at,
            )
        )
    )
    return subprocess.run(
        [
            sys.executable,
            str(SNAPSHOTTER),
            "--scan-id",
            observed_at,
            "--oldest",
            "2026-09-07",
            "--newest",
            "2026-09-13",
            "--db",
            str(db_path),
            "--events-json",
            str(events_path),
            "--observed-at",
            observed_at,
        ],
        text=True,
        capture_output=True,
        check=False,
    )


def write_events(path: Path, events: list[dict]) -> None:
    path.write_text(json.dumps(events), encoding="utf-8")


def lifecycle_rows(db_path: Path) -> list[tuple]:
    with sqlite3.connect(db_path) as conn:
        return conn.execute("""
            select intervals_event_id, name, activity_type, start_date_local,
                   marker, observed_status, last_seen_at, last_changed_at
            from intervals_workout_events
            order by intervals_event_id
            """).fetchall()


def run_reconciler(
    db_path: Path,
    live_ids_path: Path,
    *,
    oldest: str = "2026-09-07",
    newest: str = "2026-09-13",
    observed_at: str = "2026-09-07T22:30:00Z",
    delete_grace_cycles: int = 2,
) -> subprocess.CompletedProcess[str]:
    raw = json.loads(live_ids_path.read_text())
    live_ids_path.write_text(
        json.dumps(
            make_observation(
                raw,
                scan_id="scan-current",
                oldest=oldest,
                newest=newest,
                observed_at=observed_at,
            )
        )
    )
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "insert into workout_scans values (?,?,?,?)",
            ("scan-current", observed_at, oldest, newest),
        )
    return subprocess.run(
        [
            sys.executable,
            str(RECONCILER),
            "--scan-id",
            "scan-current",
            "--db",
            str(db_path),
            "--live-ids-json",
            str(live_ids_path),
            "--oldest",
            oldest,
            "--newest",
            newest,
            "--observed-at",
            observed_at,
            "--delete-grace-cycles",
            str(delete_grace_cycles),
        ],
        text=True,
        capture_output=True,
        check=False,
    )


def seed_event(
    conn: sqlite3.Connection,
    event_id: str,
    *,
    start_date: str = "2026-09-09T00:00:00",
    marker: str = "none",
    observed_status: str = "planned",
    workout_hash: str = "hash-a",
    last_seen_at: str = "2026-09-07T21:00:00Z",
    last_changed_at: str = "2026-09-07T21:00:00Z",
    missing_scan_count: int = 0,
) -> None:
    conn.execute(
        """
        insert into intervals_workout_events (
          intervals_event_id, name, activity_type, start_date_local,
          workout_doc_hash, marker, observed_status, first_seen_at,
          last_seen_at, last_changed_at
        ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event_id,
            f"Workout {event_id}",
            "Ride",
            start_date,
            workout_hash,
            marker,
            observed_status,
            "2026-09-07T20:00:00Z",
            last_seen_at,
            last_changed_at,
        ),
    )
    conn.execute(
        "update intervals_workout_events set last_observed_scan_id=?, missing_scan_count=? where intervals_event_id=?",
        ("old" if missing_scan_count else "scan-current", missing_scan_count, event_id),
    )


def seed_mapping(
    conn: sqlite3.Connection,
    event_id: str,
    workout_id: str,
    *,
    last_synced_at: str | None = "2026-09-07T21:00:00Z",
    content_hash: str | None = "hash-a",
) -> None:
    conn.execute(
        """
        insert into workout_sync_state (
          intervals_event_id, igpsport_workout_id, last_seen_at,
          last_synced_at, last_status, last_error, content_hash
        ) values (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event_id,
            workout_id,
            "2026-09-07T21:00:00Z",
            last_synced_at,
            "success" if last_synced_at else "known_mapping",
            None,
            content_hash,
        ),
    )


def remote_actions(db_path: Path) -> dict[str, tuple[str | None, str, str]]:
    with sqlite3.connect(db_path) as conn:
        return {row[0]: (row[1], row[2], row[3]) for row in conn.execute("""
                select intervals_event_id, igpsport_workout_id,
                       remote_status, desired_action
                from workout_remote_state
                order by intervals_event_id
                """)}


def test_snapshotter_records_markers_without_full_descriptions(tmp_path):
    db_path = tmp_path / "relay.db"
    events_path = tmp_path / "events.json"
    write_events(
        events_path,
        [
            {
                "id": 101,
                "category": "WORKOUT",
                "type": "Ride",
                "name": "Tempo [skip-igp]",
                "description": "secret coach details",
                "start_date_local": "2026-09-08T00:00:00",
                "workout_doc": {"steps": [{"duration": 60}]},
            },
            {
                "id": 102,
                "category": "WORKOUT",
                "type": "Ride",
                "name": "Old test",
                "description": "please [delete-igp] this one",
                "start_date_local": "2026-09-09T00:00:00",
                "workout_doc": {"steps": [{"duration": 120}]},
            },
            {
                "id": 103,
                "category": "WORKOUT",
                "type": "Ride",
                "name": "Ignored [ignore-igp]",
                "description": "do not upload",
                "start_date_local": "2026-09-10T00:00:00",
                "workout_doc": {"steps": [{"duration": 180}]},
            },
        ],
    )

    result = run_snapshotter(db_path, events_path)

    assert result.returncode == 0, result.stderr
    assert lifecycle_rows(db_path) == [
        (
            "101",
            "Tempo [skip-igp]",
            "Ride",
            "2026-09-08T00:00:00",
            "skip",
            "planned",
            "2026-09-07T21:30:00Z",
            "2026-09-07T21:30:00Z",
        ),
        (
            "102",
            "Old test",
            "Ride",
            "2026-09-09T00:00:00",
            "none",
            "planned",
            "2026-09-07T21:30:00Z",
            "2026-09-07T21:30:00Z",
        ),
        (
            "103",
            "Ignored [ignore-igp]",
            "Ride",
            "2026-09-10T00:00:00",
            "none",
            "planned",
            "2026-09-07T21:30:00Z",
            "2026-09-07T21:30:00Z",
        ),
    ]
    raw_db = db_path.read_bytes()
    assert b"secret coach details" not in raw_db
    assert b"please [delete-igp] this one" not in raw_db


def test_snapshotter_updates_changed_date_and_workout_hash(tmp_path):
    db_path = tmp_path / "relay.db"
    events_path = tmp_path / "events.json"
    write_events(
        events_path,
        [
            {
                "id": 201,
                "category": "WORKOUT",
                "type": "Ride",
                "name": "Endurance",
                "start_date_local": "2026-09-08T00:00:00",
                "workout_doc": {"steps": [{"duration": 60}]},
            }
        ],
    )
    first = run_snapshotter(db_path, events_path, observed_at="2026-09-07T21:30:00Z")
    assert first.returncode == 0, first.stderr
    with sqlite3.connect(db_path) as conn:
        first_row = conn.execute("""
            select workout_doc_hash, start_date_local, last_changed_at
            from intervals_workout_events
            where intervals_event_id = '201'
            """).fetchone()

    write_events(
        events_path,
        [
            {
                "id": 201,
                "category": "WORKOUT",
                "type": "Ride",
                "name": "Endurance",
                "start_date_local": "2026-09-11T00:00:00",
                "workout_doc": {"steps": [{"duration": 90}]},
            }
        ],
    )
    second = run_snapshotter(db_path, events_path, observed_at="2026-09-07T22:00:00Z")

    assert second.returncode == 0, second.stderr
    with sqlite3.connect(db_path) as conn:
        second_row = conn.execute("""
            select workout_doc_hash, start_date_local, last_changed_at
            from intervals_workout_events
            where intervals_event_id = '201'
            """).fetchone()

    assert second_row[0] != first_row[0]
    assert second_row[1] == "2026-09-11T00:00:00"
    assert second_row[2] == "2026-09-07T22:00:00Z"


def test_upload_confirmation_stores_current_workout_hash(tmp_path):
    db_path = tmp_path / "relay.db"
    events_path = tmp_path / "events.json"
    stdout_json = tmp_path / "stdout.json"
    stderr_log = tmp_path / "stderr.log"
    write_events(
        events_path,
        [
            {
                "id": 301,
                "category": "WORKOUT",
                "type": "Ride",
                "name": "Hash me",
                "start_date_local": "2026-09-08T00:00:00",
                "workout_doc": {"steps": [{"duration": 60}]},
            }
        ],
    )
    snapshot = run_snapshotter(db_path, events_path)
    assert snapshot.returncode == 0, snapshot.stderr
    stdout_json.write_text(
        '{"ok": true, "source": "igpsport", "listed": 1, "uploaded": 1, "skipped": 0, "failed": 0, "uploaded_map": {"301": 7001}}\n',
        encoding="utf-8",
    )
    stderr_log.write_text("", encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            str(RECORDER),
            "--scan-id",
            "2026-09-07T21:30:00Z",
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

    assert result.returncode == 0, result.stderr
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("""
            select s.content_hash, e.workout_doc_hash
            from workout_sync_state s
            join intervals_workout_events e
              on e.intervals_event_id = s.intervals_event_id
            where s.intervals_event_id = '301'
            """).fetchone()
    assert row[0] == row[1]


def test_reconciler_derives_workout_lifecycle_actions(tmp_path):
    db_path = tmp_path / "relay.db"
    live_ids_path = tmp_path / "live-ids.json"
    run_recorder(db_path, tmp_path)

    with sqlite3.connect(db_path) as conn:
        seed_event(conn, "needs-upload")
        seed_event(conn, "unchanged")
        seed_mapping(conn, "unchanged", "1001")
        seed_event(conn, "remote-missing")
        seed_mapping(conn, "remote-missing", "1002")
        seed_event(
            conn,
            "changed",
            workout_hash="hash-b",
            last_changed_at="2026-09-07T22:10:00Z",
        )
        seed_mapping(conn, "changed", "1003", last_synced_at="2026-09-07T20:00:00Z")
        seed_event(conn, "skip", marker="skip")
        seed_mapping(conn, "skip", "1004")
        seed_event(conn, "ignore", marker="ignore")
        seed_mapping(conn, "ignore", "1005")
        seed_event(conn, "delete-existing", marker="delete")
        seed_mapping(conn, "delete-existing", "1006")
        seed_event(conn, "delete-missing", marker="delete")
        seed_mapping(conn, "delete-missing", "1007")
        seed_event(
            conn,
            "disappeared-existing",
            last_seen_at="2026-09-07T20:30:00Z",
            missing_scan_count=2,
        )
        seed_mapping(conn, "disappeared-existing", "1008")
        seed_event(
            conn,
            "disappeared-missing",
            last_seen_at="2026-09-07T20:30:00Z",
            missing_scan_count=2,
        )
        seed_mapping(conn, "disappeared-missing", "1009")

    live_ids_path.write_text(
        json.dumps([1001, 1003, 1004, 1005, 1006, 1008]), encoding="utf-8"
    )

    result = run_reconciler(db_path, live_ids_path)

    assert result.returncode == 0, result.stderr
    assert remote_actions(db_path) == {
        "changed": ("1003", "exists", "update"),
        "delete-existing": ("1006", "exists", "none"),
        "delete-missing": ("1007", "missing", "upload"),
        "disappeared-existing": ("1008", "exists", "manual_delete_needed"),
        "disappeared-missing": ("1009", "missing", "forget_mapping"),
        "ignore": ("1005", "exists", "none"),
        "needs-upload": (None, "unknown", "upload"),
        "remote-missing": ("1002", "missing", "upload"),
        "skip": ("1004", "exists", "hold"),
        "unchanged": ("1001", "exists", "none"),
    }
