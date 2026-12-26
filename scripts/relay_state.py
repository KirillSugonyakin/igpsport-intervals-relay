"""Additive relay schema migrations. No upstream configuration is stored here."""

import sqlite3

COROS_SCHEMA_VERSION = 8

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
    (
        """
        alter table sync_runs add column unsupported integer
        """,
        """
        alter table sync_runs add column verification_failed integer
        """,
    ),
    (
        """
        create table if not exists coros_activity_exports (
          account text not null,
          activity_id text not null,
          state text not null check (state in (
            'pending', 'retry', 'staging', 'submitting', 'accepted', 'verified', 'held'
          )),
          first_seen_at integer not null,
          next_attempt_at integer not null,
          local_day text,
          start_time integer,
          duration_seconds integer,
          provider_id text,
          fit_sha256 text,
          trace_sha256 text,
          claim_token text,
          job_id text,
          label_id text,
          attempt_count integer not null default 0,
          reason text,
          primary key (account, activity_id),
          unique (account, provider_id),
          unique (account, fit_sha256),
          unique (account, label_id)
        )
        """,
        """
        create table if not exists coros_export_backoff (
          account text primary key,
          retry_at integer not null
        )
        """,
        """
        create index if not exists coros_activity_exports_due
          on coros_activity_exports (account, state, next_attempt_at)
        """,
    ),
    ("""create table if not exists coros_uncertain_matches (
    account text not null, activity_id text not null, last_cycle text not null,
    checks integer not null check (checks between 1 and 2),
    primary key (account, activity_id)
    )""",),
    (
        "alter table coros_activity_exports add column compatibility_original_sha256 text",
        "alter table coros_activity_exports add column compatibility_original_job_id text",
    ),
)


def init_db(conn: sqlite3.Connection) -> None:
    if conn.in_transaction:
        raise ValueError("migration_requires_idle_connection")
    conn.execute("begin immediate")
    try:
        version = conn.execute("pragma user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise ValueError("unsupported_schema")
        for index in range(version, len(MIGRATIONS)):
            if index + 1 == COROS_SCHEMA_VERSION:
                # The isolated COROS pilot and production used different
                # version 7 migrations. Preserve both sets of run counters.
                columns = {row[1] for row in conn.execute("pragma table_info(sync_runs)")}
                for column in ("pending", "verification_failed"):
                    if column not in columns:
                        conn.execute(f"alter table sync_runs add column {column} integer")
            for statement in MIGRATIONS[index]:
                conn.execute(statement)
            conn.execute(f"pragma user_version={index + 1}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise


if __name__ == "__main__":
    import sys
    from contextlib import closing
    from pathlib import Path

    path = Path(sys.argv[1])
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as connection:
        init_db(connection)
