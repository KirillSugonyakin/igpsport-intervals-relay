"""Validated, sanitized inputs shared by the lifecycle entry points."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path


class ObservationError(ValueError):
    pass


def utc_timestamp(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError
        return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except (ValueError, TypeError, AttributeError):
        raise ObservationError("invalid_timestamp") from None


def valid_id(value: object) -> str:
    if (
        isinstance(value, bool)
        or not isinstance(value, (str, int))
        or not str(value).strip()
    ):
        raise ObservationError("invalid_id")
    return str(value)


def canonical_hash(value: object) -> str:
    try:
        encoded = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
    except (TypeError, ValueError):
        raise ObservationError("invalid_event") from None
    return hashlib.sha256(encoded.encode()).hexdigest()


def event_fingerprint(event: dict) -> str:
    return "v1:" + canonical_hash(
        {
            key: event.get(key)
            for key in ("name", "type", "start_date_local", "workout_doc")
        }
    )


def event_date(value: object) -> str:
    if not isinstance(value, str):
        raise ObservationError("invalid_event_date")
    try:
        datetime.fromisoformat(value)
    except ValueError:
        raise ObservationError("invalid_event_date") from None
    return value


def normalize_event(event: dict) -> dict:
    if not isinstance(event, dict):
        raise ObservationError("invalid_event")
    event_id = valid_id(event.get("id"))
    start = event_date(event.get("start_date_local"))
    for field in ("name", "type", "description"):
        if event.get(field) is not None and not isinstance(event[field], str):
            raise ObservationError("invalid_event")
    text = ((event.get("name") or "") + "\n" + (event.get("description") or "")).lower()
    marker = "skip" if "[skip-igp]" in text else "none"
    doc = event.get("workout_doc")
    if (
        event.get("completed")
        or event.get("paired_event_id")
        or event.get("activity_id")
    ):
        status = "completed"
    elif event.get("category") != "WORKOUT":
        status = "ignored"
    elif (
        not isinstance(doc, dict)
        or not isinstance(doc.get("steps"), list)
        or not doc["steps"]
    ):
        status = "no_steps"
    else:
        status = "planned"
    return dict(
        id=event_id,
        name=(event.get("name") or "Workout")[:128],
        activity_type=event.get("type") or "Ride",
        start_date_local=start,
        workout_doc_hash=canonical_hash(doc) if isinstance(doc, dict) else None,
        export_fingerprint=event_fingerprint(event),
        marker=marker,
        observed_status=status,
    )


def make_observation(
    items: list, *, scan_id: str, oldest: str, newest: str, observed_at: str
) -> dict:
    return dict(
        scan_id=scan_id,
        oldest=oldest,
        newest=newest,
        observed_at=utc_timestamp(observed_at),
        items=items,
    )


def validate_observation(
    payload: object, *, kind: str, scan_id: str, oldest: str, newest: str
) -> dict:
    if not isinstance(payload, dict):
        raise ObservationError("invalid_observation")
    try:
        if date.fromisoformat(oldest) > date.fromisoformat(newest):
            raise ValueError
    except (TypeError, ValueError):
        raise ObservationError("invalid_window") from None
    if not scan_id or any(
        payload.get(k) != v
        for k, v in (("scan_id", scan_id), ("oldest", oldest), ("newest", newest))
    ):
        raise ObservationError("observation_mismatch")
    observed_at = utc_timestamp(payload.get("observed_at"))
    items = payload.get("items")
    if not isinstance(items, list):
        raise ObservationError("invalid_items")
    if kind == "live_ids":
        items = sorted({valid_id(item) for item in items})
    elif kind == "events":
        clean, seen = [], set()
        fields = {
            "id",
            "name",
            "activity_type",
            "start_date_local",
            "workout_doc_hash",
            "export_fingerprint",
            "marker",
            "observed_status",
        }
        for event in items:
            if not isinstance(event, dict) or set(event) != fields:
                raise ObservationError("invalid_event")
            key = valid_id(event["id"])
            if key in seen:
                raise ObservationError("duplicate_event")
            seen.add(key)
            event_date(event["start_date_local"])
            if (
                event["marker"] not in {"none", "skip"}
                or event["observed_status"]
                not in {"planned", "completed", "ignored", "no_steps"}
                or not isinstance(event["name"], str)
                or len(event["name"]) > 128
                or not isinstance(event["activity_type"], str)
                or not isinstance(event["export_fingerprint"], str)
                or not event["export_fingerprint"].startswith("v1:")
            ):
                raise ObservationError("invalid_event")
            clean.append(dict(event, id=key))
        items = clean
    else:
        raise ObservationError("invalid_kind")
    return make_observation(
        items, scan_id=scan_id, oldest=oldest, newest=newest, observed_at=observed_at
    )


def read_observation(path: Path, **kwargs) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ObservationError("invalid_observation") from None
    return validate_observation(payload, **kwargs)


def write_json(path: Path, payload: dict, *, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(
                payload, stream, ensure_ascii=True, sort_keys=True, allow_nan=False
            )
            stream.write("\n")
        if mode is not None:
            os.chmod(name, mode)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
