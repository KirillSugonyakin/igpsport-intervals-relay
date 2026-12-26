#!/usr/bin/env python3
"""Publish sanitized COROS cycle metrics and collect them for Netdata."""

import argparse
import json
import sys
import time
from pathlib import Path

DEFAULT_SNAPSHOT = Path("/var/lib/relay-to-intervals/metrics/coros.json")
COUNTERS = (
    "uploaded", "linked", "skipped", "verified", "failed", "conflicted", "pending", "unsupported",
)
AUTH_CODES = {
    "coros_account_mismatch", "coros_login_failed", "coros_login_rate_limited", "coros_login_secret_invalid",
    "coros_reauthorization_required", "coros_registration_auth_unknown",
    "coros_session_missing", "coros_session_invalid", "coros_session_permissions",
}
CHARTS = (
    ("coros_health", "COROS sync health", "status", ("healthy", "fresh", "reauthorization_required")),
    ("coros_matches", "Unresolved COROS activity matches", "activities", ("unresolved_matches",)),
    ("coros_cycle_age", "Age of the last COROS sync cycle", "seconds", ("last_cycle_age",)),
    ("coros_activity_counts", "Activities in the last COROS sync cycle", "activities", COUNTERS),
)


def write_snapshot(path, summary_file, ok, interval, *, now):
    from relay_observations import write_json
    from relay_output import safe_summary

    try:
        summary = safe_summary(json.loads(summary_file.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        summary = {}
    code = summary.get("code")
    reauthorization_required = code in AUTH_CODES
    if code == "coros_rate_limited":
        reauthorization_required = bool(health_metrics(path, now=now)["reauthorization_required"])
    write_json(path, {
        "unresolved_matches": (summary["unresolved_matches"] if "unresolved_matches" in summary
                               else health_metrics(path, now=now).get("unresolved_matches", 0)),
        "completed_at": now,
        "interval": interval,
        "ok": ok and summary.get("ok") is True and not summary.get("failed", 0),
        "reauthorization_required": reauthorization_required,
        "counts": {key: summary[key] for key in COUNTERS if key in summary},
    }, mode=0o644)


def health_metrics(path, *, now):
    metrics = {"healthy": 0, "fresh": 0, "reauthorization_required": 0}
    try:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return metrics
    if not isinstance(snapshot, dict):
        return metrics
    completed = snapshot.get("completed_at")
    interval = snapshot.get("interval")
    if (
        type(completed) is not int or type(interval) is not int or interval <= 0
        or not 0 <= completed <= now or type(snapshot.get("ok")) is not bool
    ):
        return metrics
    age = now - completed
    fresh = age <= 2 * interval
    metrics.update(
        last_cycle_age=age,
        healthy=int(fresh and snapshot.get("ok") is True),
        fresh=int(fresh),
        reauthorization_required=int(snapshot.get("reauthorization_required") is True),
    )
    unresolved = snapshot.get("unresolved_matches", 0)
    if type(unresolved) is int and unresolved >= 0:
        metrics["unresolved_matches"] = unresolved
    counts = snapshot.get("counts")
    if fresh and isinstance(counts, dict):
        metrics.update({
            key: counts[key] for key in COUNTERS
            if type(counts.get(key)) is int and counts[key] >= 0
        })
    return metrics


def collect(path, interval, *, once):
    for chart_id, title, units, dimensions in CHARTS:
        print(f"CHART relay.{chart_id} '' '{title}' '{units}' 'COROS' 'relay.{chart_id}' line 95000 {interval}")
        for dimension in dimensions:
            print(f"DIMENSION {dimension} '' absolute 1 1")
    while True:
        metrics = health_metrics(path, now=int(time.time()))
        for chart_id, _, _, dimensions in CHARTS:
            print(f"BEGIN relay.{chart_id}")
            for dimension in dimensions:
                if dimension in metrics:
                    print(f"SET {dimension} = {metrics[dimension]}")
            print("END")
        sys.stdout.flush()
        if once:
            return
        time.sleep(interval)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    if argv[:1] == ["write"]:
        parser.add_argument("--path", type=Path, required=True)
        parser.add_argument("--stdout-json", type=Path, required=True)
        parser.add_argument("--ok", choices=("0", "1"), required=True)
        parser.add_argument("--interval", type=int, required=True)
        args = parser.parse_args(argv[1:])
        write_snapshot(args.path, args.stdout_json, args.ok == "1", args.interval, now=int(time.time()))
    else:
        parser.add_argument("interval", type=int, nargs="?", default=30)
        parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
        parser.add_argument("--once", action="store_true")
        args = parser.parse_args(argv)
        collect(args.snapshot, max(1, args.interval), once=args.once)


if __name__ == "__main__":
    main(sys.argv[1:])
