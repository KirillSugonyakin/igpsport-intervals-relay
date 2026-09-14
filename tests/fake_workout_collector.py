"""Offline collector double; the other lifecycle entry points remain real."""

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from relay_observations import normalize_event, make_observation, write_json

parser = argparse.ArgumentParser()
for name in ("env-file", "scan-id", "oldest", "newest"):
    parser.add_argument("--" + name, required=True)
parser.add_argument("--events-json")
parser.add_argument("--live-ids-json")
args = parser.parse_args()
if args.events_json and os.environ.get("FAKE_CALENDAR_FAIL"):
    raise SystemExit(1)
if args.live_ids_json and os.environ.get("FAKE_REMOTE_FAIL"):
    raise SystemExit(1)
if args.live_ids_json and os.environ.get("FAKE_INVALID_REMOTE"):
    Path(args.live_ids_json).write_text("synthetic invalid input")
    raise SystemExit(0)
items = (
    [
        normalize_event(
            {
                "id": 12345,
                "name": os.environ.get("FAKE_EVENT_NAME", "Test workout"),
                "category": "WORKOUT",
                "type": "Ride",
                "start_date_local": args.oldest + "T00:00:00",
                "workout_doc": {"steps": [{"duration": 60}]},
            }
        )
    ]
    if args.events_json
    else [67890]
)
write_json(
    Path(args.events_json or args.live_ids_json),
    make_observation(
        items,
        scan_id=args.scan_id,
        oldest=args.oldest,
        newest=args.newest,
        observed_at=datetime.now(timezone.utc).isoformat(),
    ),
)
