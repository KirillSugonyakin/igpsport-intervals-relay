import json
import pytest
from relay_observations import (
    ObservationError,
    read_observation,
    normalize_event,
    event_fingerprint,
    make_observation,
)

EVENT = {
    "id": 1,
    "category": "WORKOUT",
    "type": "Ride",
    "name": "Tempo",
    "start_date_local": "2026-09-09T00:00:00",
    "workout_doc": {"steps": [{"duration": 60}]},
}


@pytest.mark.parametrize("payload", [None, [], {}, "bad", {"items": []}])
def test_invalid_envelope_rejected(tmp_path, payload):
    path = tmp_path / "input.json"
    path.write_text(json.dumps(payload))
    with pytest.raises(ObservationError):
        read_observation(
            path,
            kind="live_ids",
            scan_id="s1",
            oldest="2026-09-08",
            newest="2026-09-14",
        )


@pytest.mark.parametrize("contents", [None, "not json"])
def test_missing_or_malformed_is_not_empty(tmp_path, contents):
    path = tmp_path / "input.json"
    if contents is not None:
        path.write_text(contents)
    with pytest.raises(ObservationError):
        read_observation(
            path,
            kind="live_ids",
            scan_id="s1",
            oldest="2026-09-08",
            newest="2026-09-14",
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("scan_id", "old"),
        ("oldest", "2026-09-07"),
        ("newest", "2026-09-15"),
        ("observed_at", "2026-09-08"),
    ],
)
def test_mismatched_or_naive_envelope_rejected(tmp_path, field, value):
    payload = make_observation(
        [],
        scan_id="s1",
        oldest="2026-09-08",
        newest="2026-09-14",
        observed_at="2026-09-08T10:00:00Z",
    )
    payload[field] = value
    path = tmp_path / "input.json"
    path.write_text(json.dumps(payload))
    with pytest.raises(ObservationError):
        read_observation(
            path,
            kind="live_ids",
            scan_id="s1",
            oldest="2026-09-08",
            newest="2026-09-14",
        )


@pytest.mark.parametrize("items", [[1, True], [1, {}], [1, ""], [1, None]])
def test_partial_invalid_remote_list_rejected(tmp_path, items):
    path = tmp_path / "input.json"
    path.write_text(
        json.dumps(
            make_observation(
                items,
                scan_id="s1",
                oldest="2026-09-08",
                newest="2026-09-14",
                observed_at="2026-09-08T10:00:00Z",
            )
        )
    )
    with pytest.raises(ObservationError):
        read_observation(
            path,
            kind="live_ids",
            scan_id="s1",
            oldest="2026-09-08",
            newest="2026-09-14",
        )


def test_verified_empty_list_accepted(tmp_path):
    path = tmp_path / "input.json"
    path.write_text(
        json.dumps(
            make_observation(
                [],
                scan_id="s1",
                oldest="2026-09-08",
                newest="2026-09-14",
                observed_at="2026-09-08T10:00:00Z",
            )
        )
    )
    assert (
        read_observation(
            path,
            kind="live_ids",
            scan_id="s1",
            oldest="2026-09-08",
            newest="2026-09-14",
        )["items"]
        == []
    )


def test_description_and_document_not_serialized():
    result = normalize_event(dict(EVENT, description="synthetic-private [skip-igp]"))
    assert result["marker"] == "skip"
    assert "synthetic-private" not in json.dumps(result)
    assert "workout_doc" not in result
    assert result["observed_status"] == "planned"


@pytest.mark.parametrize(
    "field,value",
    [
        ("name", "New name"),
        ("type", "Run"),
        ("start_date_local", "2026-09-10T00:00:00"),
        ("workout_doc", {"steps": [{"duration": 120}]}),
    ],
)
def test_export_changes_affect_fingerprint(field, value):
    assert event_fingerprint(EVENT) != event_fingerprint(dict(EVENT, **{field: value}))


def test_fingerprint_stable_for_object_order():
    assert event_fingerprint(EVENT) == event_fingerprint(
        dict(reversed(list(EVENT.items())))
    )


@pytest.mark.parametrize(
    "event",
    [dict(EVENT, id=True), dict(EVENT, id=""), dict(EVENT, start_date_local="wrong")],
)
def test_malformed_event_rejected(event):
    with pytest.raises(ObservationError):
        normalize_event(event)


@pytest.mark.parametrize(
    "changes,status",
    [
        ({"completed": True}, "completed"),
        ({"category": "OTHER"}, "ignored"),
        ({"workout_doc": {}}, "no_steps"),
        ({"workout_doc": None}, "no_steps"),
    ],
)
def test_observed_status(changes, status):
    assert normalize_event(dict(EVENT, **changes))["observed_status"] == status


def test_only_skip_marker_has_synchronization_meaning():
    assert (
        normalize_event(
            dict(EVENT, name="Test [skip-igp]", description="[delete-igp]")
        )["marker"]
        == "skip"
    )
    assert (
        normalize_event(
            dict(EVENT, name="Test [ignore-igp]", description="[delete-igp]")
        )["marker"]
        == "none"
    )


def test_duplicate_normalized_events_rejected(tmp_path):
    event = normalize_event(EVENT)
    payload = make_observation(
        [event, event],
        scan_id="s1",
        oldest="2026-09-08",
        newest="2026-09-14",
        observed_at="2026-09-08T10:00:00Z",
    )
    path = tmp_path / "events.json"
    path.write_text(json.dumps(payload))
    with pytest.raises(ObservationError, match="duplicate_event"):
        read_observation(
            path, kind="events", scan_id="s1", oldest="2026-09-08", newest="2026-09-14"
        )
