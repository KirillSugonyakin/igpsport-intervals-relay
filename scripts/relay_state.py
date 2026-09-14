"""Additive relay schema migrations. No upstream configuration is stored here."""

import sqlite3

MIGRATIONS = (
    (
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
          downloaded integer,
          recorded_at text not null
        )
        """,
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
        """,
        """
        create table if not exists intervals_workout_events (
          intervals_event_id text primary key,
          name text not null,
          activity_type text not null,
          start_date_local text,
          workout_doc_hash text,
          marker text not null,
          observed_status text not null,
          first_seen_at text not null,
          last_seen_at text not null,
          last_changed_at text not null
        )
        """,
        """
        create table if not exists workout_remote_state (
          intervals_event_id text primary key,
          igpsport_workout_id text,
          remote_status text not null,
          desired_action text not null,
          last_remote_seen_at text,
          last_upload_attempt_at text,
          last_upload_success_at text,
          last_error text
        )
        """,
    ),
    (
        """
        create table workout_scans (scan_id text primary key, observed_at text not null, oldest text not null, newest text not null)
        """,
        """
        alter table intervals_workout_events add column last_observed_scan_id text
        """,
        """
        alter table intervals_workout_events add column missing_scan_count integer not null default 0
        """,
        """
        alter table intervals_workout_events add column export_fingerprint text
        """,
        """
        alter table workout_sync_state add column export_fingerprint text
        """,
    ),
    (
        """
        alter table sync_runs add column linked integer
        """,
    ),
    (
        """
        alter table sync_runs add column updated integer
        """,
        """
        alter table sync_runs add column recreated integer
        """,
        """
        alter table sync_runs add column conflicted integer
        """,
        """
        alter table sync_runs add column description_truncated integer
        """,
        """
        alter table sync_runs add column no_steps integer
        """,
        """
        alter table workout_sync_state add column source_identity_hash text
        """,
        """
        alter table workout_sync_state add column fallback_slot_hash text
        """,
        """
        update intervals_workout_events set marker='skip' where marker='ignore'
        """,
        """
        update intervals_workout_events set marker='none' where marker='delete'
        """,
    ),
    (
        """
        alter table workout_sync_state add column upstream_export_fingerprint text
        """,
    ),
    (
        """
        alter table sync_runs add column selected integer
        """,
        """
        alter table sync_runs add column verified integer
        """,
        """
        alter table sync_runs add column unchanged integer
        """,
        """
        alter table sync_runs add column source_missing integer
        """,
    ),
)


def init_db(conn: sqlite3.Connection) -> None:
    version = conn.execute("pragma user_version").fetchone()[0]
    if version > len(MIGRATIONS):
        raise ValueError("unsupported_schema")
    if conn.in_transaction:
        raise ValueError("migration_requires_idle_connection")
    for index in range(version, len(MIGRATIONS)):
        conn.execute("begin immediate")
        try:
            for statement in MIGRATIONS[index]:
                conn.execute(statement)
            conn.execute(f"pragma user_version={index + 1}")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
