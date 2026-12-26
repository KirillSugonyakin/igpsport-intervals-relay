"""Atomic process health; never calls an upstream API."""

from __future__ import annotations
import argparse
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from relay_observations import utc_timestamp, write_json

STATUSES = {"starting", "running", "success", "degraded", "failure"}
STAGES = {"startup", "sync", "complete", "lifecycle", "upstream", "processing"}
MODES = {"sync-activities", "upload-workouts", "sync-rider-settings", "export-coros-activities"}


def valid_modes(value):
    if not isinstance(value, str) or not value:
        raise ValueError("invalid_health")
    modes = value.split(",")
    if any(mode not in MODES for mode in modes) or len(modes) != len(set(modes)):
        raise ValueError("invalid_health")
    return modes


def now_text():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def valid_document(payload):
    if not isinstance(payload, dict):
        raise ValueError("invalid_health")
    uuid.UUID(payload["session_id"])
    valid_modes(payload["mode"])
    if payload["status"] not in STATUSES or payload["stage"] not in STAGES:
        raise ValueError("invalid_health")
    for key in ("interval", "cycle"):
        if type(payload[key]) is not int or payload[key] < 0:
            raise ValueError("invalid_health")
    if payload["last_completion_status"] not in {
        None,
        "success",
        "failure",
        "degraded",
    }:
        raise ValueError("invalid_health")
    for key in ("started_at", "finished_at", "last_success_at"):
        if payload[key] is not None:
            utc_timestamp(payload[key])
    return payload


def check_health(
    payload: dict, *, now: datetime, different_session: str | None = None
) -> bool:
    try:
        valid_document(payload)
        if payload["session_id"] == different_session or payload["status"] not in {
            "success",
            "running",
        }:
            return False
        if (
            payload["last_completion_status"] != "success"
            or not payload["last_success_at"]
        ):
            return False
        last = datetime.fromisoformat(
            utc_timestamp(payload["last_success_at"]).replace("Z", "+00:00")
        )
        age = (now - last).total_seconds()
        return 0 <= age <= payload["interval"] + 600
    except (ValueError, TypeError, KeyError, AttributeError):
        return False


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("start", "cycle-start", "finish", "check"):
        command = commands.add_parser(name)
        command.add_argument("--path", required=True)
        if name == "start":
            command.add_argument("--session-id", required=True)
            command.add_argument("--mode", required=True)
            command.add_argument("--interval", required=True, type=int)
        elif name == "cycle-start":
            command.add_argument("--cycle", required=True, type=int)
        elif name == "finish":
            command.add_argument(
                "--status", choices=("success", "degraded", "failure"), required=True
            )
            command.add_argument("--stage", choices=sorted(STAGES), required=True)
        else:
            command.add_argument("--different-session")
    args = parser.parse_args()
    try:
        path = Path(args.path)
        if args.command == "start":
            document = dict(
                session_id=args.session_id,
                mode=args.mode,
                interval=args.interval,
                cycle=0,
                status="starting",
                stage="startup",
                started_at=now_text(),
                finished_at=None,
                last_success_at=None,
                last_completion_status=None,
            )
        else:
            document = valid_document(json.loads(path.read_text(encoding="utf-8")))
            if args.command == "check":
                selected = {
                    key: document[key]
                    for key in (
                        "session_id",
                        "mode",
                        "cycle",
                        "status",
                        "stage",
                        "started_at",
                        "finished_at",
                    )
                }
                print(json.dumps(selected, sort_keys=True))
                return (
                    0
                    if check_health(
                        document,
                        now=datetime.now(timezone.utc),
                        different_session=args.different_session,
                    )
                    else 1
                )
            if args.command == "cycle-start":
                document.update(
                    cycle=args.cycle,
                    status="running",
                    stage="sync",
                    started_at=now_text(),
                    finished_at=None,
                )
            else:
                if document["status"] != "running" or document["cycle"] < 1:
                    raise ValueError("invalid_health_transition")
                document.update(
                    status=args.status,
                    stage=args.stage,
                    finished_at=now_text(),
                    last_completion_status=args.status,
                )
                if args.status == "success":
                    document["last_success_at"] = document["finished_at"]
        write_json(path, valid_document(document))
        return 0
    except Exception:
        print('{"code":"invalid_health"}')
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
