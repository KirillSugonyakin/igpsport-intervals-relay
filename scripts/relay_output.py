"""Safe summary reporting; raw command output must never reach relay logs."""

import argparse
import json
from pathlib import Path

COUNTERS = (
    "listed",
    "uploaded",
    "updated",
    "recreated",
    "linked",
    "skipped",
    "failed",
    "conflicted",
    "description_truncated",
    "no_steps",
    "unsupported",
    "verification_failed",
    "downloaded",
    "selected",
    "verified",
    "unchanged",
    "source_missing",
    "pending",
    "unresolved_matches",
)


COROS_CODES = frozenset({
    "activity_read_failed", "coros_account_mismatch", "coros_activity_not_in_window",
    "coros_calendar_day_mismatch", "coros_compatibility_destination_changed", "coros_database_unavailable",
    "coros_import_failed",
    "coros_import_status_invalid", "coros_export_failed", "coros_export_range_invalid",
    "coros_generated_rowing_invalid", "coros_listing_incomplete", "coros_rate_limited", "coros_read_failed",
    "coros_login_failed", "coros_login_rate_limited", "coros_login_secret_invalid",
    "coros_reauthorization_required", "coros_registration_auth_unknown",
    "coros_registration_rate_limited", "coros_registration_unknown",
    "coros_session_refresh_failed", "coros_session_invalid", "coros_session_missing", "coros_session_permissions", "coros_staging_failed",
    "intervals_key_required",
})


def safe_summary(payload: object) -> dict:
    if not isinstance(payload, dict) or not isinstance(payload.get("ok"), bool):
        raise ValueError("invalid_summary")
    result = {"ok": payload["ok"]}
    if "source" in payload:
        if payload["source"] not in ("igpsport", "coros"):
            raise ValueError("invalid_summary")
        result["source"] = payload["source"]
    code = payload.get("code")
    if result.get("source") == "coros" and isinstance(code, str) and code in COROS_CODES:
        result["code"] = code
    for key in COUNTERS:
        if key in payload:
            value = payload[key]
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError("invalid_summary")
            result[key] = value
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stdout-json", required=True)
    parser.add_argument("--exit-code", type=int, required=True)
    args = parser.parse_args()
    try:
        summary = safe_summary(
            json.loads(Path(args.stdout_json).read_text(encoding="utf-8"))
        )
    except (ValueError, OSError):
        print("result code=invalid_summary")
        return 1
    print("result " + " ".join(f"{key}={value}" for key, value in summary.items()))
    if args.exit_code or not summary["ok"] or summary.get("failed", 0):
        print(f"result code=upstream_failed exit_code={args.exit_code}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
