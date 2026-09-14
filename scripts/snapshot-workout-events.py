#!/usr/bin/env python3
"""Apply one fully validated calendar observation atomically."""

from __future__ import annotations
import argparse
import sqlite3
from pathlib import Path
from relay_state import init_db
from relay_observations import make_observation, read_observation, validate_observation

FIELDS = (
    "name",
    "activity_type",
    "start_date_local",
    "workout_doc_hash",
    "marker",
    "observed_status",
    "export_fingerprint",
)


def apply_snapshot(conn, *, scan_id, oldest, newest, observed_at, events):
    observation = validate_observation(
        make_observation(
            events,
            scan_id=scan_id,
            oldest=oldest,
            newest=newest,
            observed_at=observed_at,
        ),
        kind="events",
        scan_id=scan_id,
        oldest=oldest,
        newest=newest,
    )
    observed_at = observation["observed_at"]
    with conn:
        conn.execute("begin immediate")
        previous_scan = conn.execute(
            "select oldest,newest from workout_scans where scan_id=?", (scan_id,)
        ).fetchone()
        if previous_scan:
            if tuple(previous_scan) != (oldest, newest):
                raise ValueError("observation_mismatch")
            return False
        conn.execute(
            "insert into workout_scans values (?,?,?,?)",
            (scan_id, observed_at, oldest, newest),
        )
        for event in observation["items"]:
            key = event["id"]
            values = tuple(event[field] for field in FIELDS)
            previous = conn.execute(
                "select "
                + ",".join(FIELDS)
                + ",last_changed_at from intervals_workout_events where intervals_event_id=?",
                (key,),
            ).fetchone()
            changed_at = (
                previous[-1]
                if previous is not None and tuple(previous[:-1]) == values
                else observed_at
            )
            conn.execute(
                "insert into intervals_workout_events (intervals_event_id,"
                + ",".join(FIELDS)
                + ",first_seen_at,last_seen_at,last_changed_at,last_observed_scan_id,missing_scan_count) values (?,?,?,?,?,?,?,?,?,?,?,?,0) on conflict(intervals_event_id) do update set "
                + ",".join(field + "=excluded." + field for field in FIELDS)
                + ",last_seen_at=excluded.last_seen_at,last_changed_at=excluded.last_changed_at,last_observed_scan_id=excluded.last_observed_scan_id,missing_scan_count=0",
                (key, *values, observed_at, observed_at, changed_at, scan_id),
            )
        conn.execute(
            "update intervals_workout_events set missing_scan_count=case when substr(start_date_local,1,10) between ? and ? then missing_scan_count+1 else 0 end where last_observed_scan_id is null or last_observed_scan_id<>?",
            (oldest, newest, scan_id),
        )
    return True


def main():
    parser = argparse.ArgumentParser()
    for arg in ("db", "events-json", "scan-id", "oldest", "newest", "observed-at"):
        parser.add_argument("--" + arg, required=True)
    args = parser.parse_args()
    try:
        observation = read_observation(
            Path(args.events_json),
            kind="events",
            scan_id=args.scan_id,
            oldest=args.oldest,
            newest=args.newest,
        )
        path = Path(args.db)
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path) as conn:
            init_db(conn)
            apply_snapshot(
                conn,
                scan_id=args.scan_id,
                oldest=args.oldest,
                newest=args.newest,
                observed_at=observation["observed_at"],
                events=observation["items"],
            )
        return 0
    except Exception:
        print('{"ok":false,"code":"snapshot_failed"}')
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
