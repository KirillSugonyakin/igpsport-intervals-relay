from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


def test_relay_json_logs_have_ten_megabyte_aggregate_budget():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    logging = compose["services"]["relay"]["logging"]

    assert logging["driver"] == "json-file"
    max_size = logging["options"]["max-size"]
    max_files = int(logging["options"]["max-file"])
    assert max_size.endswith("m")
    assert int(max_size.removesuffix("m")) * max_files == 10
    assert max_files > 1
