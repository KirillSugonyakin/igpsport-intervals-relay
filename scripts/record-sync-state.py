#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def read_optional_json(path_text: str | None) -> dict[str, Any]:
    if not path_text:
        return {}
    path = Path(path_text)
    if not path.exists():
        return {}
    return read_json(path)


def int_field(payload: dict[str, Any], key: str) -> int | None:
    value = payload.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def digest_field(value: object) -> str | None:
    if not isinstance(value, str) or len(value) != 64:
        return None
    lowered = value.lower()
    return lowered if all(char in "0123456789abcdef" for char in lowered) else None


from relay_state import init_db


def record_run(
    conn: sqlite3.Connection,
    *,
    mode: str,
    status: str,
    exit_code: int,
    payload: dict[str, Any],
    recorded_at: str,
) -> None:
    from relay_output import safe_summary

    try:
        payload = safe_summary(payload)
    except ValueError:
        payload = {}
    ok = payload.get("ok")
    conn.execute(
        """
        insert into sync_runs (
          mode,
          status,
          exit_code,
          ok,
          source,
          listed,
          uploaded,
          updated,
          recreated,
          linked,
          skipped,
          failed,
          conflicted,
          description_truncated,
          no_steps,
          unsupported,
          verification_failed,
          downloaded,
          selected,
          verified,
          unchanged,
          source_missing,
          pending,
          recorded_at
        ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            mode,
            status,
            exit_code,
            int(ok) if isinstance(ok, bool) else None,
            payload.get("source") if isinstance(payload.get("source"), str) else None,
            int_field(payload, "listed"),
            int_field(payload, "uploaded"),
            int_field(payload, "updated"),
            int_field(payload, "recreated"),
            int_field(payload, "linked"),
            int_field(payload, "skipped"),
            int_field(payload, "failed"),
            int_field(payload, "conflicted"),
            int_field(payload, "description_truncated"),
            int_field(payload, "no_steps"),
            int_field(payload, "unsupported"),
            int_field(payload, "verification_failed"),
            int_field(payload, "downloaded"),
            int_field(payload, "selected"),
            int_field(payload, "verified"),
            int_field(payload, "unchanged"),
            int_field(payload, "source_missing"),
            int_field(payload, "pending"),
            recorded_at,
        ),
    )


def save_mapping(
    conn,
    *,
    event_id,
    workout_id,
    recorded_at,
    status,
    confirmed=False,
    scan_id=None,
    source_identity_hash=None,
    fallback_slot_hash=None,
    upstream_export_fingerprint=None,
):
    from relay_observations import valid_id

    event_id, workout_id = valid_id(event_id), valid_id(workout_id)
    previous = conn.execute(
        """select igpsport_workout_id,last_synced_at,content_hash,
                  export_fingerprint,last_status,source_identity_hash,
                  fallback_slot_hash,upstream_export_fingerprint
           from workout_sync_state where intervals_event_id=?""",
        (event_id,),
    ).fetchone()
    synced_at, content_hash, fingerprint = None, None, None
    if previous and previous[0] == workout_id:
        synced_at, content_hash = previous[1:3]
        fingerprint = previous[3]
        source_identity_hash = source_identity_hash or previous[5]
        fallback_slot_hash = fallback_slot_hash or previous[6]
        upstream_export_fingerprint = upstream_export_fingerprint or previous[7]
        if status == "known_mapping":
            status = previous[4]
    if confirmed:
        synced_at = recorded_at
        current = (
            conn.execute(
                "select workout_doc_hash,export_fingerprint from intervals_workout_events where intervals_event_id=? and last_observed_scan_id=?",
                (event_id, scan_id),
            ).fetchone()
            if scan_id
            else None
        )
        if current:
            content_hash = current[0]
            fingerprint = current[1]
    conn.execute(
        """
        insert into workout_sync_state (
          intervals_event_id,igpsport_workout_id,last_seen_at,last_synced_at,
          last_status,last_error,content_hash,export_fingerprint,
          source_identity_hash,fallback_slot_hash,upstream_export_fingerprint
        ) values (?,?,?,?,?,NULL,?,?,?,?,?)
        on conflict(intervals_event_id) do update set
        igpsport_workout_id=excluded.igpsport_workout_id,last_seen_at=excluded.last_seen_at,
        last_synced_at=excluded.last_synced_at,last_status=excluded.last_status,last_error=NULL,
        content_hash=excluded.content_hash,export_fingerprint=excluded.export_fingerprint,
        source_identity_hash=excluded.source_identity_hash,
        fallback_slot_hash=excluded.fallback_slot_hash,
        upstream_export_fingerprint=excluded.upstream_export_fingerprint
        """,
        (
            event_id,
            workout_id,
            recorded_at,
            synced_at,
            status,
            content_hash,
            fingerprint,
            source_identity_hash,
            fallback_slot_hash,
            upstream_export_fingerprint,
        ),
    )


def record_uploaded_map(conn, *, mode, status, payload, recorded_at, scan_id=None):
    verified_map = payload.get("synced_map")
    uploaded_map = verified_map
    if not isinstance(uploaded_map, dict):
        uploaded_map = payload.get("uploaded_map")
    if mode != "upload-workouts" or not isinstance(uploaded_map, dict):
        return
    from relay_output import safe_summary

    try:
        summary = safe_summary(payload)
        confirmed = isinstance(verified_map, dict) or (
            status == "success" and summary["ok"] is True
        )
    except ValueError:
        confirmed = False
    for event_id, workout_id in uploaded_map.items():
        save_mapping(
            conn,
            event_id=event_id,
            workout_id=workout_id,
            recorded_at=recorded_at,
            status="success" if confirmed else "failure",
            confirmed=confirmed,
            scan_id=scan_id,
        )


def record_known_mappings(
    conn, *, mode, payload, recorded_at, confirmed=False, scan_id=None
):
    uploaded_map = payload.get("uploaded_map")
    if mode != "upload-workouts":
        return
    if isinstance(uploaded_map, dict):
        for event_id, workout_id in uploaded_map.items():
            save_mapping(
                conn,
                event_id=event_id,
                workout_id=workout_id,
                recorded_at=recorded_at,
                status="known_mapping",
            )

    records = payload.get("workout_records")
    if not isinstance(records, dict):
        return
    for record in records.values():
        if not isinstance(record, dict):
            continue
        event_id, workout_id = record.get("event_id"), record.get("remote_id")
        if event_id is None or workout_id is None:
            continue
        save_mapping(
            conn,
            event_id=event_id,
            workout_id=workout_id,
            recorded_at=recorded_at,
            status="success" if confirmed else "known_mapping",
            confirmed=confirmed,
            scan_id=scan_id,
            source_identity_hash=digest_field(record.get("source_key")),
            fallback_slot_hash=digest_field(record.get("slot_key")),
            upstream_export_fingerprint=digest_field(
                record.get("export_fingerprint")
            ),
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--mode", required=True)
    parser.add_argument("--status", required=True, choices=("success", "failure"))
    parser.add_argument("--exit-code", required=True, type=int)
    parser.add_argument("--stdout-json", required=True)
    parser.add_argument("--stderr-log", required=True)
    parser.add_argument("--upstream-config")
    parser.add_argument("--scan-id")
    parser.add_argument("--mappings-only", action="store_true")
    args = parser.parse_args()

    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    payload = read_json(Path(args.stdout_json))
    upstream_config = read_optional_json(args.upstream_config)
    recorded_at = utc_now()

    with sqlite3.connect(db_path) as conn:
        init_db(conn)
        try:
            from relay_output import safe_summary

            summary = safe_summary(payload)
            records_confirmed = args.status == "success" and summary["ok"] is True
        except ValueError:
            records_confirmed = False
        if not args.mappings_only:
            record_run(
                conn,
                mode=args.mode,
                status=args.status,
                exit_code=args.exit_code,
                payload=payload,
                recorded_at=recorded_at,
            )
        record_known_mappings(
            conn,
            mode=args.mode,
            payload={
                "uploaded_map": upstream_config.get("uploaded_workouts"),
                "workout_records": upstream_config.get("workout_records"),
            }
            if isinstance(upstream_config, dict)
            else {},
            recorded_at=recorded_at,
            confirmed=records_confirmed,
            scan_id=args.scan_id,
        )
        record_uploaded_map(
            conn,
            mode=args.mode,
            status=args.status,
            payload=payload,
            recorded_at=recorded_at,
            scan_id=args.scan_id,
        )
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception:
        print('{"ok":false,"code":"state_write_failed"}')
        code = 1
    raise SystemExit(code)
