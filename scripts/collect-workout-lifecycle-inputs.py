#!/usr/bin/env python3
"""Collect lifecycle evidence without serializing raw upstream data."""

from __future__ import annotations
import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from relay_observations import (
    valid_id,
    ObservationError,
    make_observation,
    normalize_event,
    validate_observation,
    write_json,
)


def fetch_intervals_events(api_key, oldest, newest, *, session=None, url=None):
    if url is None:
        from intervalssync.intervals_icu import INTERVALS_EVENTS_URL

        url = INTERVALS_EVENTS_URL
    if session is None:
        import requests

        with requests.Session() as owned:
            return fetch_intervals_events(
                api_key, oldest, newest, session=owned, url=url
            )
    response = session.get(
        url,
        params={
            "category": "WORKOUT",
            "resolve": "true",
            "oldest": oldest.isoformat(),
            "newest": newest.isoformat(),
        },
        auth=("API_KEY", api_key),
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list) or any(
        not isinstance(item, dict) for item in payload
    ):
        raise ObservationError("invalid_events_response")
    return payload


def fetch_complete_remote_ids(session, headers, *, region, list_page=None):
    if list_page is None:
        from intervalssync.igpsport.workout import list_custom_workouts

        list_page = list_custom_workouts
    ids = set()
    for page_index in range(1, 1001):
        payload = list_page(session, headers, page_index, 50, region=region)
        if (
            not isinstance(payload, dict)
            or type(payload.get("code")) is not int
            or payload["code"] != 0
        ):
            raise ObservationError("invalid_remote_response")
        data = payload.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise ObservationError("invalid_remote_response")
        items = data["items"]
        if not items:
            return ids
        for item in items:
            if not isinstance(item, dict):
                raise ObservationError("invalid_remote_item")
            value = next(
                (
                    item[key]
                    for key in ("workoutId", "id", "workout_id")
                    if item.get(key) is not None
                ),
                None,
            )
            key = valid_id(value)
            if key in ids:
                raise ObservationError("repeated_remote_id")
            ids.add(key)
    raise ObservationError("remote_page_limit")


def fetch_igpsport_workout_ids(user, password, region_name):
    import requests
    from intervalssync.igpsport.core import login
    from intervalssync.igpsport.region import resolve_region
    from functools import partial

    with requests.Session() as session:
        session.request = partial(session.request, timeout=30)
        region = resolve_region(region_name)
        headers = login(session, user, password, region)
        return fetch_complete_remote_ids(session, headers, region=region)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", required=True)
    parser.add_argument("--scan-id", required=True)
    parser.add_argument("--oldest", required=True)
    parser.add_argument("--newest", required=True)
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--events-json")
    output.add_argument("--live-ids-json")
    args = parser.parse_args()
    try:
        from intervalssync.cli.env import load_igpsport_credentials

        credentials = load_igpsport_credentials(Path(args.env_file))
        if args.events_json:
            events = fetch_intervals_events(
                credentials.intervals_api_key,
                date.fromisoformat(args.oldest),
                date.fromisoformat(args.newest),
            )
            items = [normalize_event(event) for event in events]
            kind, path = "events", args.events_json
        else:
            items = list(
                fetch_igpsport_workout_ids(
                    credentials.igp_user,
                    credentials.igp_password,
                    credentials.igp_region,
                )
            )
            kind, path = "live_ids", args.live_ids_json
        envelope = make_observation(
            items,
            scan_id=args.scan_id,
            oldest=args.oldest,
            newest=args.newest,
            observed_at=datetime.now(timezone.utc).isoformat(),
        )
        envelope = validate_observation(
            envelope,
            kind=kind,
            scan_id=args.scan_id,
            oldest=args.oldest,
            newest=args.newest,
        )
        write_json(Path(path), envelope)
        print(json.dumps({"ok": True, "count": len(envelope["items"])}))
        return 0
    except Exception:
        print('{"ok":false,"code":"observation_failed"}')
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
