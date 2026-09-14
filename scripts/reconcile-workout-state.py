#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def parse_datetime(value):
    if not value:
        return None
    try:
        from relay_observations import utc_timestamp

        return datetime.fromisoformat(utc_timestamp(value).replace("Z", "+00:00"))
    except ValueError:
        return None


from relay_state import init_db


def fetch_events(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    conn.row_factory = sqlite3.Row
    return conn.execute("""
        select e.intervals_event_id,
               e.start_date_local,
               e.workout_doc_hash,
               e.marker,
               e.observed_status,
               e.last_seen_at,
               e.last_changed_at,
               e.last_observed_scan_id, e.missing_scan_count, e.export_fingerprint,
               s.export_fingerprint as synced_fingerprint,
               s.igpsport_workout_id,
               s.content_hash,
               s.last_synced_at,
               s.last_status
        from intervals_workout_events e
        left join workout_sync_state s
          on s.intervals_event_id = e.intervals_event_id
        order by e.intervals_event_id
        """).fetchall()


def is_in_window(start_date_local: str | None, oldest: date, newest: date) -> bool:
    start = parse_date(start_date_local)
    return start is not None and oldest <= start <= newest


def is_changed(row):
    if row["export_fingerprint"] and row["synced_fingerprint"]:
        return row["export_fingerprint"] != row["synced_fingerprint"]
    changed_at = parse_datetime(row["last_changed_at"])
    synced_at = parse_datetime(row["last_synced_at"])
    return changed_at is not None and synced_at is not None and changed_at > synced_at


def remote_exists(workout_id: str | None, live_ids: set[str]) -> bool:
    return workout_id is not None and str(workout_id) in live_ids


def derive_action(
    row, *, live_ids, oldest, newest, observed_at, delete_grace_cycles, scan_id
):
    if delete_grace_cycles < 1:
        raise ValueError("invalid_grace")
    workout_id = row["igpsport_workout_id"]
    exists = remote_exists(workout_id, live_ids)
    status = "exists" if exists else "missing" if workout_id else "unknown"
    marker = row["marker"]
    if marker == "skip":
        return status, "hold"
    if not is_in_window(row["start_date_local"], oldest, newest) or row[
        "observed_status"
    ] in {"completed", "ignored", "no_steps"}:
        return status, "hold"
    if row["last_observed_scan_id"] != scan_id:
        if not workout_id or row["missing_scan_count"] < delete_grace_cycles:
            return status, "hold"
        return status, "manual_delete_needed" if exists else "forget_mapping"
    if not workout_id or not exists:
        return status, "upload"
    return status, "update" if is_changed(row) else "none"


def upsert_remote_state(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    *,
    remote_status: str,
    desired_action: str,
    observed_at: str,
    live_ids: set[str],
) -> None:
    workout_id = row["igpsport_workout_id"]
    last_remote_seen_at = observed_at if remote_exists(workout_id, live_ids) else None
    last_upload_success_at = (
        row["last_synced_at"] if row["last_status"] == "success" else None
    )
    conn.execute(
        """
        insert into workout_remote_state (
          intervals_event_id,
          igpsport_workout_id,
          remote_status,
          desired_action,
          last_remote_seen_at,
          last_upload_attempt_at,
          last_upload_success_at,
          last_error
        ) values (?, ?, ?, ?, ?, ?, ?, ?)
        on conflict(intervals_event_id) do update set
          igpsport_workout_id = excluded.igpsport_workout_id,
          remote_status = excluded.remote_status,
          desired_action = excluded.desired_action,
          last_remote_seen_at = coalesce(excluded.last_remote_seen_at, workout_remote_state.last_remote_seen_at),
          last_upload_success_at = coalesce(
            excluded.last_upload_success_at,
            workout_remote_state.last_upload_success_at
          ),
          last_error = excluded.last_error
        """,
        (
            row["intervals_event_id"],
            workout_id,
            remote_status,
            desired_action,
            last_remote_seen_at,
            None,
            last_upload_success_at,
            None,
        ),
    )


def main():
    parser = argparse.ArgumentParser()
    for arg in ("db", "live-ids-json", "oldest", "newest", "observed-at", "scan-id"):
        parser.add_argument("--" + arg, required=True)
    parser.add_argument("--delete-grace-cycles", type=int, default=2)
    args = parser.parse_args()
    try:
        from relay_observations import read_observation

        observation = read_observation(
            Path(args.live_ids_json),
            kind="live_ids",
            scan_id=args.scan_id,
            oldest=args.oldest,
            newest=args.newest,
        )
        live_ids = set(observation["items"])
        counters = {}
        with sqlite3.connect(args.db) as conn:
            init_db(conn)
            scan = conn.execute(
                "select oldest,newest from workout_scans where scan_id=?",
                (args.scan_id,),
            ).fetchone()
            if scan != (args.oldest, args.newest):
                raise ValueError("missing_calendar_scan")
            for row in fetch_events(conn):
                status, action = derive_action(
                    row,
                    live_ids=live_ids,
                    oldest=date.fromisoformat(args.oldest),
                    newest=date.fromisoformat(args.newest),
                    observed_at=observation["observed_at"],
                    delete_grace_cycles=args.delete_grace_cycles,
                    scan_id=args.scan_id,
                )
                upsert_remote_state(
                    conn,
                    row,
                    remote_status=status,
                    desired_action=action,
                    observed_at=observation["observed_at"],
                    live_ids=live_ids,
                )
                counters[action] = counters.get(action, 0) + 1
        print(json.dumps({"ok": True, "actions": counters}, sort_keys=True))
        return 0
    except Exception:
        print('{"ok":false,"code":"reconciliation_failed"}')
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
