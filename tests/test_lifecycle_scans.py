import importlib.util
import sqlite3
from pathlib import Path
from datetime import date
import pytest
from relay_state import init_db
from relay_observations import normalize_event


def entry(name):
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).parents[1] / "scripts" / name
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def conn():
    db = sqlite3.connect(":memory:")
    init_db(db)
    yield db
    db.close()


EVENT = {
    "id": "1",
    "category": "WORKOUT",
    "name": "Tempo",
    "type": "Ride",
    "start_date_local": "2026-09-09T00:00:00",
    "workout_doc": {"steps": [{"duration": 60}]},
}


def scan(conn, number, events, oldest="2026-09-08", newest="2026-09-14"):
    return entry("snapshot-workout-events.py").apply_snapshot(
        conn,
        scan_id=f"scan-{number}",
        oldest=oldest,
        newest=newest,
        observed_at=f"2026-09-08T{10+number//2:02d}:{30*(number%2):02d}:00Z",
        events=[normalize_event(e) for e in events],
    )


def derive(conn, number, live_ids={"1001"}):
    module = entry("reconcile-workout-state.py")
    row = module.fetch_events(conn)[0]
    return module.derive_action(
        row,
        live_ids=live_ids,
        oldest=date(2026, 9, 8),
        newest=date(2026, 9, 14),
        observed_at="2026-09-08T11:00:00Z",
        delete_grace_cycles=2,
        scan_id=f"scan-{number}",
    )


def mapping(conn):
    conn.execute(
        "insert into workout_sync_state (intervals_event_id,igpsport_workout_id,last_seen_at,last_status) values ('1','1001','2026-09-08T10:00:00Z','known_mapping')"
    )
    conn.commit()


def test_two_actual_scans_and_replay(conn):
    assert scan(conn, 0, [EVENT])
    mapping(conn)
    assert derive(conn, 0) == ("exists", "none")
    scan(conn, 1, [])
    assert derive(conn, 1) == ("exists", "hold")
    assert not scan(conn, 1, [])
    assert derive(conn, 1) == ("exists", "hold")
    scan(conn, 2, [])
    assert derive(conn, 2) == ("exists", "manual_delete_needed")
    assert derive(conn, 2, set()) == ("missing", "forget_mapping")
    scan(conn, 3, [EVENT])
    assert derive(conn, 3) == ("exists", "none")
    assert (
        conn.execute(
            "select missing_scan_count from intervals_workout_events"
        ).fetchone()[0]
        == 0
    )


def test_window_expiry_resets_absence(conn):
    scan(conn, 0, [EVENT])
    mapping(conn)
    scan(conn, 1, [])
    scan(conn, 2, [], oldest="2026-09-10", newest="2026-09-16")
    assert (
        conn.execute(
            "select missing_scan_count from intervals_workout_events"
        ).fetchone()[0]
        == 0
    )


def test_absent_unmapped_event_holds(conn):
    scan(conn, 0, [EVENT])
    scan(conn, 1, [])
    scan(conn, 2, [])
    assert derive(conn, 2) == ("unknown", "hold")


@pytest.mark.parametrize(
    "changes", [{"completed": True}, {"category": "OTHER"}, {"workout_doc": {}}]
)
def test_ineligible_unmapped_event_holds(conn, changes):
    scan(conn, 0, [dict(EVENT, **changes)])
    assert derive(conn, 0) == ("unknown", "hold")


def test_legacy_delete_text_is_ordinary_workout_text(conn):
    scan(conn, 0, [dict(EVENT, name="Tempo [delete-igp]")])
    assert derive(conn, 0) == ("unknown", "upload")


def test_date_only_edit_updates(conn):
    scan(conn, 0, [EVENT])
    mapping(conn)
    conn.execute(
        "update workout_sync_state set export_fingerprint=(select export_fingerprint from intervals_workout_events)"
    )
    conn.commit()
    scan(conn, 1, [dict(EVENT, start_date_local="2026-09-10T00:00:00")])
    assert derive(conn, 1) == ("exists", "update")
