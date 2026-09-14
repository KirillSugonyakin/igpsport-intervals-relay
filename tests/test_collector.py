import importlib.util
from datetime import date
from pathlib import Path
import pytest


def load_collector():
    spec = importlib.util.spec_from_file_location(
        "collector",
        Path(__file__).parents[1] / "scripts/collect-workout-lifecycle-inputs.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Session:
    def __init__(self, payload):
        self.payload = payload
        self.params = None

    def get(self, url, **kwargs):
        self.params = kwargs["params"]
        return self

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def test_collector_accepts_empty_and_uses_supplied_bounds():
    collector = load_collector()
    session = Session([])
    assert (
        collector.fetch_intervals_events(
            "fake", date(2026, 9, 8), date(2026, 9, 14), session=session, url="offline"
        )
        == []
    )
    assert session.params["oldest"] == "2026-09-08"
    assert session.params["newest"] == "2026-09-14"


@pytest.mark.parametrize("payload", [{}, [1], [{"id": 1}, None]])
def test_collector_rejects_partial_or_non_list_response(payload):
    from relay_observations import ObservationError

    with pytest.raises(ObservationError):
        load_collector().fetch_intervals_events(
            "fake",
            date(2026, 9, 8),
            date(2026, 9, 14),
            session=Session(payload),
            url="offline",
        )


def test_collector_does_not_convert_network_error_to_empty():
    class Broken(Session):
        def get(self, *args, **kwargs):
            raise OSError("synthetic failure")

    with pytest.raises(OSError):
        load_collector().fetch_intervals_events(
            "fake",
            date(2026, 9, 8),
            date(2026, 9, 14),
            session=Broken([]),
            url="offline",
        )


@pytest.mark.parametrize(
    "bad_page",
    [
        {"code": 1, "data": {"items": []}},
        {"code": 0},
        {"code": 0, "data": {}},
        {"code": 0, "data": {"items": [None]}},
        {"code": 0, "data": {"items": [{}]}},
        {"code": 0, "data": {"items": [{"id": True}]}},
    ],
)
def test_remote_pagination_rejects_errors_after_valid_page(bad_page):
    from relay_observations import ObservationError

    pages = iter([{"code": 0, "data": {"items": [{"workoutId": 1}]}}, bad_page])
    with pytest.raises(ObservationError):
        load_collector().fetch_complete_remote_ids(
            None, {}, region="offline", list_page=lambda *args, **kwargs: next(pages)
        )


def test_remote_pagination_requires_verified_empty_final_page():
    pages = iter(
        [
            {"code": 0, "data": {"items": [{"workoutId": 1}]}},
            {"code": 0, "data": {"items": [{"id": "2"}]}},
            {"code": 0, "data": {"items": []}},
        ]
    )
    called = []

    def page(session, headers, index, size, **kwargs):
        called.append(index)
        return next(pages)

    assert load_collector().fetch_complete_remote_ids(
        None, {}, region="offline", list_page=page
    ) == {"1", "2"}
    assert called == [1, 2, 3]


def test_repeated_remote_page_fails_closed():
    from relay_observations import ObservationError

    with pytest.raises(ObservationError):
        load_collector().fetch_complete_remote_ids(
            None,
            {},
            region="offline",
            list_page=lambda *args, **kwargs: {
                "code": 0,
                "data": {"items": [{"id": 1}]},
            },
        )
