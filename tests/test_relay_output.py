import json
import subprocess
import sys
from pathlib import Path

import pytest
from relay_output import safe_summary


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "relay_output.py"


def test_error_text_is_never_copied():
    assert safe_summary(
        {"ok": False, "source": "igpsport", "failed": 1, "error": "private-sentinel"}
    ) == {"ok": False, "source": "igpsport", "failed": 1}


def test_activity_and_workout_counters_are_logged_in_stable_order(tmp_path):
    payload = tmp_path / "summary.json"
    payload.write_text(
        json.dumps(
            {
                "ok": True,
                "source": "igpsport",
                "listed": 10,
                "uploaded": 0,
                "updated": 2,
                "recreated": 1,
                "linked": 1,
                "skipped": 9,
                "failed": 0,
                "conflicted": 0,
                "description_truncated": 1,
                "no_steps": 0,
                "unsupported": 2,
                "verification_failed": 1,
                "downloaded": 1,
                "activity_map": {"private-activity-id": "private-external-id"},
            }
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--stdout-json",
            str(payload),
            "--exit-code",
            "0",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert result.stdout == (
        "result ok=True source=igpsport listed=10 uploaded=0 updated=2 recreated=1 "
        "linked=1 skipped=9 failed=0 conflicted=0 description_truncated=1 "
        "no_steps=0 unsupported=2 verification_failed=1 downloaded=1\n"
    )
    assert "private-activity-id" not in result.stdout


def test_rider_counters_are_allowlisted_but_values_and_statuses_are_not():
    assert safe_summary(
        {
            "ok": True,
            "source": "igpsport",
            "selected": 10,
            "updated": 2,
            "verified": 2,
            "unchanged": 7,
            "source_missing": 1,
            "failed": 0,
            "field_statuses": {"ftp": "verified"},
            "source_values": {"weight": 71.2},
        }
    ) == {
        "ok": True,
        "source": "igpsport",
        "updated": 2,
        "failed": 0,
        "selected": 10,
        "verified": 2,
        "unchanged": 7,
        "source_missing": 1,
    }


@pytest.mark.parametrize(
    "payload",
    [
        [],
        None,
        {},
        {"ok": "yes"},
        {"ok": True, "source": "private-sentinel"},
        {"ok": True, "uploaded": True},
        {"ok": True, "uploaded": {}},
        {"ok": True, "linked": True},
        {"ok": True, "linked": -1},
        {"ok": True, "linked": 1.0},
        {"ok": True, "updated": -1},
        {"ok": True, "recreated": True},
        {"ok": True, "conflicted": 1.0},
        {"ok": True, "description_truncated": {}},
        {"ok": True, "failed": -1},
    ],
)
def test_invalid_fields_rejected(payload):
    with pytest.raises(ValueError, match="invalid_summary"):
        safe_summary(payload)


@pytest.mark.parametrize("code", ["coros_reauthorization_required", "coros_import_failed"])
def test_coros_status_codes_are_allowlisted(code):
    assert safe_summary({
        "ok": False, "source": "coros", "code": code,
        "error": "private", "pending": 1,
    }) == {
        "ok": False, "source": "coros", "code": code,
        "pending": 1,
    }
    assert "code" not in safe_summary({"ok": False, "source": "coros", "code": "private"})
