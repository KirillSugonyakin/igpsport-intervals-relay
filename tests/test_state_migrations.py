import sqlite3
from pathlib import Path
import pytest
import relay_state


def test_upgrade_preserves_legacy_mapping_and_is_idempotent():
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        (Path(__file__).parent / "fixtures/legacy-schema.sql").read_text()
    )
    conn.execute(
        "insert into workout_sync_state values ('event', 'remote', 'old-hash', 'seen', NULL, 'known_mapping', NULL)"
    )
    conn.commit()
    relay_state.init_db(conn)
    relay_state.init_db(conn)
    assert conn.execute(
        "select intervals_event_id, igpsport_workout_id, content_hash, last_synced_at, export_fingerprint from workout_sync_state"
    ).fetchall() == [("event", "remote", "old-hash", None, None)]
    assert conn.execute("pragma user_version").fetchone() == (10,)
    conn.execute(
        "select missing_scan_count, last_observed_scan_id, export_fingerprint from intervals_workout_events"
    )


def test_fresh_database_supports_all_entry_points():
    conn = sqlite3.connect(":memory:")
    relay_state.init_db(conn)
    tables = {
        r[0] for r in conn.execute("select name from sqlite_master where type='table'")
    }
    assert {
        "sync_runs",
        "workout_sync_state",
        "intervals_workout_events",
        "workout_remote_state",
        "workout_scans",
    } <= tables
    sync_columns = {
        row[1] for row in conn.execute("pragma table_info(sync_runs)")
    }
    assert {
        "linked",
        "updated",
        "recreated",
        "conflicted",
        "description_truncated",
        "selected",
        "verified",
        "unchanged",
        "source_missing",
        "unsupported",
        "verification_failed",
    } <= sync_columns
    workout_columns = {
        row[1] for row in conn.execute("pragma table_info(workout_sync_state)")
    }
    assert {
        "source_identity_hash",
        "fallback_slot_hash",
        "upstream_export_fingerprint",
    } <= workout_columns


def test_version_2_upgrade_preserves_run_and_adds_nullable_linked(monkeypatch):
    conn = sqlite3.connect(":memory:")
    migrations = relay_state.MIGRATIONS
    monkeypatch.setattr(relay_state, "MIGRATIONS", migrations[:2])
    relay_state.init_db(conn)
    conn.execute(
        """
        insert into sync_runs (
          mode,status,exit_code,ok,source,listed,uploaded,skipped,failed,downloaded,recorded_at
        ) values ('sync-activities','success',0,1,'igpsport',10,0,10,0,1,'2026-09-08T00:00:00Z')
        """
    )
    conn.commit()

    monkeypatch.setattr(relay_state, "MIGRATIONS", migrations)
    relay_state.init_db(conn)
    relay_state.init_db(conn)

    assert conn.execute("pragma user_version").fetchone() == (10,)
    assert conn.execute(
        "select mode,listed,downloaded,linked from sync_runs"
    ).fetchall() == [("sync-activities", 10, 1, None)]


def test_failed_migration_rolls_back_schema_and_version(monkeypatch):
    conn = sqlite3.connect(":memory:")
    relay_state.init_db(conn)
    monkeypatch.setattr(
        relay_state,
        "MIGRATIONS",
        relay_state.MIGRATIONS
        + (("create table partial (id integer)", "invalid sql"),),
    )
    with pytest.raises(sqlite3.DatabaseError):
        relay_state.init_db(conn)
    assert conn.execute("pragma user_version").fetchone() == (10,)
    assert (
        conn.execute("select name from sqlite_master where name='partial'").fetchall()
        == []
    )


def test_newer_schema_is_rejected():
    conn = sqlite3.connect(":memory:")
    conn.execute("pragma user_version=999")
    with pytest.raises(ValueError, match="unsupported_schema"):
        relay_state.init_db(conn)


def test_version_3_upgrade_migrates_legacy_markers(monkeypatch):
    conn = sqlite3.connect(":memory:")
    migrations = relay_state.MIGRATIONS
    monkeypatch.setattr(relay_state, "MIGRATIONS", migrations[:3])
    relay_state.init_db(conn)
    for event_id, marker in (("1", "ignore"), ("2", "delete"), ("3", "skip")):
        conn.execute(
            """
            insert into intervals_workout_events (
              intervals_event_id,name,activity_type,start_date_local,
              workout_doc_hash,marker,observed_status,first_seen_at,last_seen_at,
              last_changed_at,last_observed_scan_id,missing_scan_count,export_fingerprint
            ) values (?,?, 'Ride','2026-09-10',NULL,?,'planned','t','t','t',NULL,0,NULL)
            """,
            (event_id, f"event-{event_id}", marker),
        )
    conn.commit()

    monkeypatch.setattr(relay_state, "MIGRATIONS", migrations)
    relay_state.init_db(conn)

    assert conn.execute(
        "select intervals_event_id,marker from intervals_workout_events order by intervals_event_id"
    ).fetchall() == [("1", "skip"), ("2", "none"), ("3", "skip")]


def test_coros_exports_share_existing_relay_database(tmp_path):
    path = tmp_path / "relay.db"
    with sqlite3.connect(path) as connection:
        relay_state.init_db(connection)
        connection.execute(
            "insert into coros_activity_exports "
            "(account, activity_id, state, first_seen_at, next_attempt_at) "
            "values ('eu:123', 'i1', 'pending', 42, 42)"
        )
    with sqlite3.connect(path) as connection:
        relay_state.init_db(connection)
        assert connection.execute(
            "select activity_id, state from coros_activity_exports"
        ).fetchall() == [("i1", "pending")]
        assert connection.execute("select count(*) from sync_runs").fetchone() == (0,)


def test_coros_migration_preserves_production_verification_counts(monkeypatch):
    conn = sqlite3.connect(":memory:")
    migrations = relay_state.MIGRATIONS
    monkeypatch.setattr(relay_state, "MIGRATIONS", migrations[:7])
    relay_state.init_db(conn)
    conn.execute(
        "insert into sync_runs (mode,status,exit_code,recorded_at,unsupported,verification_failed) "
        "values ('upload-workouts','success',0,'t',2,3)"
    )
    conn.commit()

    monkeypatch.setattr(relay_state, "MIGRATIONS", migrations)
    relay_state.init_db(conn)
    relay_state.init_db(conn)

    assert conn.execute("pragma user_version").fetchone() == (10,)
    assert conn.execute("select unsupported,verification_failed,pending from sync_runs").fetchall() == [
        (2, 3, None)
    ]
    assert conn.execute("select count(*) from coros_activity_exports").fetchone() == (0,)


def test_coros_migration_preserves_pilot_checkpoint(monkeypatch):
    conn = sqlite3.connect(":memory:")
    migrations = relay_state.MIGRATIONS
    monkeypatch.setattr(relay_state, "MIGRATIONS", migrations[:8])
    relay_state.init_db(conn)
    # The pilot already had COROS tables and pending counts at version 7.
    conn.execute("alter table sync_runs drop column verification_failed")
    conn.execute("pragma user_version=7")
    conn.execute(
        "insert into coros_activity_exports "
        "(account,activity_id,state,first_seen_at,next_attempt_at,job_id,label_id) "
        "values ('eu:123','i1','verified',42,42,'job','label')"
    )
    conn.execute(
        "insert into sync_runs (mode,status,exit_code,recorded_at,pending,unsupported) "
        "values ('export-coros-activities','success',0,'t',1,2)"
    )
    conn.commit()

    monkeypatch.setattr(relay_state, "MIGRATIONS", migrations)
    relay_state.init_db(conn)
    relay_state.init_db(conn)

    assert conn.execute("pragma user_version").fetchone() == (10,)
    assert conn.execute("select job_id,label_id from coros_activity_exports").fetchall() == [("job", "label")]
    assert conn.execute("select pending,unsupported,verification_failed from sync_runs").fetchall() == [
        (1, 2, None)
    ]


def test_coros_compatibility_upgrade_preserves_export_ledger(monkeypatch):
    conn = sqlite3.connect(":memory:")
    migrations = relay_state.MIGRATIONS
    monkeypatch.setattr(relay_state, "MIGRATIONS", migrations[:9])
    relay_state.init_db(conn)
    conn.execute(
        """insert into coros_activity_exports
           (account,activity_id,state,first_seen_at,next_attempt_at,fit_sha256,job_id,label_id,attempt_count)
           values ('eu:123','i1','verified',10,20,'original','job','label',1)"""
    )
    conn.commit()

    monkeypatch.setattr(relay_state, "MIGRATIONS", migrations)
    relay_state.init_db(conn)
    relay_state.init_db(conn)
    assert conn.execute(
        """select state,fit_sha256,job_id,label_id,attempt_count,
                  compatibility_original_sha256,compatibility_original_job_id from coros_activity_exports"""
    ).fetchone() == ("verified", "original", "job", "label", 1, None, None)
