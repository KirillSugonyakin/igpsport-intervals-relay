"""Run via docker run --network none --entrypoint python3 -i IMAGE < this file."""

import json
import inspect
import os
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from intervalssync.cli.config import CliConfig
from intervalssync.cli.main import _build_parser
from intervalssync.igpsport.core import SyncResult
from intervalssync.igpsport.workout import WorkoutUploadResult, icu_workout_doc_to_igps
from intervalssync.igpsport.profile_sync import (
    RiderSettingsSyncResult,
    parse_rider_fields,
)
from intervalssync.igpsport.zone_map import ZONE_ADAPTER_VERSION
from intervalssync.intervals_icu import ActivityUploadResult
from intervalssync.igpsport.core import sync
from intervalssync.gui.config import AppConfig


scripts = Path(os.environ.get("RELAY_SMOKE_SCRIPTS", "/app/scripts")).resolve()
for command in ("authorize-coros", "export-coros-activities"):
    assert command in _build_parser()._subparsers._group_actions[0].choices

assert CliConfig().uploaded_activities == {}
assert SyncResult().linked == 0
assert "on_activity_map" in inspect.signature(sync).parameters
assert AppConfig().uploaded_activities == {}
assert (WorkoutUploadResult().updated, WorkoutUploadResult().recreated) == (0, 0)
assert parse_rider_fields("hr_zones").effective == ("max_hr", "lthr", "hr_zones")
assert RiderSettingsSyncResult((), (), {}, {}, 0, 0, 0, 0, 0, 0).failed == 0
assert ZONE_ADAPTER_VERSION == 1
created_upload = ActivityUploadResult("i-created", created=True)
linked_upload = ActivityUploadResult("i-linked", created=False)
assert (created_upload.activity_id, created_upload.created) == ("i-created", True)
assert (linked_upload.activity_id, linked_upload.created) == ("i-linked", False)


ramp = icu_workout_doc_to_igps(
    "Synthetic ramp",
    "",
    {
        "steps": [
            {
                "duration": 120,
                "ramp": True,
                "power": {"start": 60, "end": 100, "units": "%ftp"},
            }
        ]
    },
)
assert ramp is not None
steps = ramp["data"]["structure"]
assert [step["length"]["value"] for step in steps] == [60, 60]
assert [step["intensityTarget"]["minValue"] for step in steps] == [70, 90]


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    fake = root / "intervalssync"
    fake.write_text(
        """#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

command = sys.argv[1]
payload = {'ok': True, 'source': 'igpsport'}
if command == 'sync':
    count_path = Path(os.environ['STATE_DIR']) / 'activity-cycle-count'
    count = int(count_path.read_text()) + 1 if count_path.exists() else 1
    count_path.parent.mkdir(parents=True, exist_ok=True)
    count_path.write_text(str(count))
    if count == 1:
        payload.update(listed=10, downloaded=1, uploaded=0, linked=1, skipped=9, failed=0)
    else:
        payload.update(listed=10, downloaded=0, uploaded=0, linked=0, skipped=10, failed=0)
elif command == 'upload-workouts':
    count_path = Path(os.environ['STATE_DIR']) / 'workout-cycle-count'
    count = int(count_path.read_text()) + 1 if count_path.exists() else 1
    count_path.parent.mkdir(parents=True, exist_ok=True)
    count_path.write_text(str(count))
    if count == 1:
        payload.update(listed=1, uploaded=0, updated=1, recreated=0, skipped=0,
                       conflicted=0, description_truncated=0, no_steps=0, failed=0,
                       synced_map={'12345': 67890})
    else:
        payload.update(listed=1, uploaded=0, updated=0, recreated=0, skipped=1,
                       conflicted=0, description_truncated=0, no_steps=0, failed=0)
elif command == 'export-coros-activities':
    db_path = Path(sys.argv[sys.argv.index('--db-path')+1])
    import sqlite3
    with sqlite3.connect(db_path) as db:
        db.execute('select job_id from coros_activity_exports limit 0')
    payload.update(source='coros', listed=1, downloaded=1, uploaded=1, pending=1, failed=0)
elif command == 'sync-rider-settings':
    payload.update(selected=10, updated=0, verified=0, unchanged=10,
                   source_missing=0, failed=0,
                   field_statuses={'ftp': 'unchanged'})
print(json.dumps(payload))
"""
    )
    fake.chmod(0o755)
    collector = root / "collector.py"
    collector.write_text("""import sys,argparse
from pathlib import Path
from datetime import datetime,timezone
sys.path.insert(0,__RELAY_SCRIPTS__)
from relay_observations import normalize_event,make_observation,write_json
p=argparse.ArgumentParser()
for key in ('env-file','scan-id','oldest','newest','events-json','live-ids-json'): p.add_argument('--'+key)
a=p.parse_args()
items=[normalize_event(dict(id=12345,name='Synthetic',type='Ride',category='WORKOUT',start_date_local=a.oldest+'T00:00:00',workout_doc={'steps':[{'duration':60}]}))] if a.events_json else [67890]
write_json(Path(a.events_json or a.live_ids_json),make_observation(items,scan_id=a.scan_id,oldest=a.oldest,newest=a.newest,observed_at=datetime.now(timezone.utc).isoformat()))
""".replace("__RELAY_SCRIPTS__", repr(str(scripts))))
    scenarios = (
        (
            "sync-activities",
            {"RELAY_MODE": "sync-activities"},
            ["sync-activities", "sync-activities"],
        ),
        ("upload-workouts", {"RELAY_MODE": "upload-workouts"}, ["upload-workouts"]),
        (
            "coros-export",
            {"RELAY_MODES": "sync-activities,export-coros-activities",
             "COROS_EXPORT_START_DATE": "2026-01-01"},
            ["sync-activities", "export-coros-activities"],
        ),
        (
            "combined",
            {"RELAY_MODES": "sync-activities,upload-workouts"},
            ["sync-activities", "upload-workouts"],
        ),
        (
            "rider-settings",
            {"RELAY_MODE": "sync-rider-settings"},
            ["sync-rider-settings"],
        ),
    )
    for scenario, mode_env, expected_modes in scenarios:
        state = root / scenario
        repeat_env = (
            {"RUN_ONCE": "false", "MAX_CYCLES": "2", "SYNC_INTERVAL_SECONDS": "0"}
            if scenario in {"sync-activities", "upload-workouts"}
            else {"RUN_ONCE": "true"}
        )
        if scenario == "upload-workouts":
            expected_modes = ["upload-workouts", "upload-workouts"]
        env = dict(
            PATH=str(root) + ":" + os.environ["PATH"],
            INTERVALSSYNC_IGPSPORT_USER="synthetic",
            INTERVALSSYNC_IGPSPORT_PASSWORD="synthetic",
            INTERVALSSYNC_INTERVALS_API_KEY="synthetic",
            INTERVALSSYNC_ENV_FILE=str(state / "upstream.env"),
            STATE_DIR=str(state),
            FIT_DOWNLOAD_DIR=str(state / "fits"),
            RELAY_HEALTH_FILE=str(state / "health.json"),
            WORKOUT_LIFECYCLE_COLLECTOR=str(collector),
            **mode_env,
            **repeat_env,
        )
        metrics_file = state / "coros.json"
        if scenario == "coros-export":
            env["COROS_METRICS_FILE"] = str(metrics_file)
        result = subprocess.run(
            ["bash", str(scripts / "sync-loop.sh")],
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert result.returncode == 0, (scenario, result.stdout, result.stderr)
        health = subprocess.run(
            [
                "python3",
                str(scripts / "relay_health.py"),
                "check",
                "--path",
                str(state / "health.json"),
            ],
            capture_output=True,
            text=True,
        )
        assert health.returncode == 0
        with sqlite3.connect(state / "relay.db") as conn:
            assert conn.execute(
                "select mode from sync_runs order by id"
            ).fetchall() == [(mode,) for mode in expected_modes]
            assert conn.execute(
                "select distinct status,ok from sync_runs"
            ).fetchall() == [("success", 1)]
            if scenario == "sync-activities":
                assert conn.execute(
                    """
                    select mode,listed,downloaded,uploaded,linked,skipped,failed
                    from sync_runs order by id
                    """
                ).fetchall() == [
                    ("sync-activities", 10, 1, 0, 1, 9, 0),
                    ("sync-activities", 10, 0, 0, 0, 10, 0),
                ]
            if "upload-workouts" in expected_modes:
                workout_state = conn.execute(
                    "select desired_action from workout_remote_state"
                ).fetchall()
                assert workout_state == [("none",)], (
                    scenario,
                    workout_state,
                    result.stdout,
                    result.stderr,
                )
            if scenario == "upload-workouts":
                assert conn.execute(
                    """select uploaded,updated,recreated,skipped,conflicted,failed
                       from sync_runs order by id"""
                ).fetchall() == [(0, 1, 0, 0, 0, 0), (0, 0, 0, 1, 0, 0)]
            if scenario == "coros-export":
                assert conn.execute(
                    "select uploaded,pending from sync_runs where mode='export-coros-activities'"
                ).fetchall() == [(1, 1)]
                metrics_probe = subprocess.run(
                    ["python3", str(scripts / "coros_netdata.py"), "--snapshot", str(metrics_file), "--once"],
                    check=True, capture_output=True, text=True, timeout=5,
                )
                assert "SET healthy = 1" in metrics_probe.stdout
                assert "SET pending = 1" in metrics_probe.stdout
            if scenario == "rider-settings":
                assert conn.execute(
                    """select selected,updated,verified,unchanged,
                              source_missing,failed from sync_runs"""
                ).fetchall() == [(10, 0, 0, 10, 0, 0)]
        print(json.dumps(dict(scenario=scenario, completed_cycle=True, healthy=True)))
