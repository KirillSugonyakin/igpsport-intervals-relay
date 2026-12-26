import json

import coros_netdata
import pytest


def test_current_success_with_no_uploads_is_healthy(tmp_path):
    snapshot = tmp_path / "coros.json"
    summary = tmp_path / "summary.json"
    summary.write_text(json.dumps({
        "ok": True, "source": "coros", "uploaded": 0, "linked": 1,
        "activity_id": "private-activity", "token": "private-token",
    }))

    coros_netdata.write_snapshot(snapshot, summary, True, 1800, now=10_000)

    assert coros_netdata.health_metrics(snapshot, now=10_060) == {
        "healthy": 1, "fresh": 1, "reauthorization_required": 0,
        "unresolved_matches": 0, "last_cycle_age": 60, "uploaded": 0, "linked": 1,
    }
    text = snapshot.read_text()
    assert "private" not in text
    assert json.loads(text)["counts"] == {"uploaded": 0, "linked": 1}
    assert coros_netdata.health_metrics(snapshot, now=13_601)["healthy"] == 0


@pytest.mark.parametrize("code", [
    "coros_reauthorization_required", "coros_account_mismatch", "coros_login_failed",
    "coros_login_rate_limited", "coros_login_secret_invalid",
])
def test_session_error_is_unhealthy_immediately(tmp_path, code):
    snapshot = tmp_path / "coros.json"
    summary = tmp_path / "summary.json"
    summary.write_text(json.dumps({
        "ok": False, "source": "coros", "failed": 1,
        "code": code, "error": "private raw error",
    }))

    coros_netdata.write_snapshot(snapshot, summary, False, 1800, now=10_000)

    assert coros_netdata.health_metrics(snapshot, now=10_001) == {
        "healthy": 0, "fresh": 1, "reauthorization_required": 1,
        "unresolved_matches": 0, "last_cycle_age": 1, "failed": 1,
    }
    assert "private" not in snapshot.read_text()


def test_missing_or_malformed_snapshot_is_unhealthy(tmp_path):
    snapshot = tmp_path / "coros.json"
    for contents in (None, "not-json", '{"completed_at": 100, "interval": -1}'):
        if contents is not None:
            snapshot.write_text(contents)
        assert coros_netdata.health_metrics(snapshot, now=100) == {
            "healthy": 0, "fresh": 0, "reauthorization_required": 0,
        }


def test_collector_emits_numeric_netdata_dimensions(tmp_path, capsys):
    coros_netdata.collect(tmp_path / "missing.json", 30, once=True)

    output = capsys.readouterr().out
    assert "CHART relay.coros_health " in output
    assert "BEGIN relay.coros_health\nSET healthy = 0\nSET fresh = 0\n" in output
    assert "BEGIN relay.coros_cycle_age\nEND\n" in output
    assert "BEGIN relay.coros_activity_counts\nEND\n" in output

def test_relogin_warning_survives_backoff_and_clears_after_success(tmp_path):
    snapshot = tmp_path / "coros.json"
    summary = tmp_path / "summary.json"
    for offset, code in enumerate(("coros_login_rate_limited", "coros_rate_limited", None)):
        payload = {"ok": code is None, "source": "coros"}
        if code is not None:
            payload |= {"code": code, "failed": 1}
        summary.write_text(json.dumps(payload))
        coros_netdata.write_snapshot(snapshot, summary, code is None, 1800, now=10_000 + offset)
        metrics = coros_netdata.health_metrics(snapshot, now=10_001 + offset)
        assert metrics["reauthorization_required"] == int(code is not None)
        assert metrics["healthy"] == int(code is None)


def test_match_warning_survives_interrupted_check_and_clears_on_resolution(tmp_path):
    snapshot = tmp_path / "coros.json"
    summary = tmp_path / "summary.json"
    for payload, expected in [
        ({"ok": True, "unresolved_matches": 1}, 1),
        ({"ok": False, "code": "coros_reauthorization_required"}, 1),
        ({"ok": True, "unresolved_matches": 0}, 0),
    ]:
        summary.write_text(json.dumps({"source": "coros", **payload}))
        coros_netdata.write_snapshot(snapshot, summary, payload["ok"], 1800, now=100)
        assert coros_netdata.health_metrics(snapshot, now=100)["unresolved_matches"] == expected
