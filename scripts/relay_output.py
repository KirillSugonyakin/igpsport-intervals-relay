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
    "downloaded",
    "selected",
    "verified",
    "unchanged",
    "source_missing",
)


def safe_summary(payload: object) -> dict:
    if not isinstance(payload, dict) or not isinstance(payload.get("ok"), bool):
        raise ValueError("invalid_summary")
    result = {"ok": payload["ok"]}
    if "source" in payload:
        if payload["source"] != "igpsport":
            raise ValueError("invalid_summary")
        result["source"] = payload["source"]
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
