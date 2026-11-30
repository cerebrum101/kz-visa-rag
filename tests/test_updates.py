import json

import pytest

pytest.importorskip("requests")
pytest.importorskip("trafilatura")

from scripts.check_updates import diff_stats, norm  # noqa: E402


def test_norm_collapses_whitespace():
    assert norm("a  b\n\nc   d") == "a b c d"


def test_diff_stats_counts_and_samples():
    old = "The nonimmigrant visa application fee is $185 for visitor visas\napply online"
    new = "The nonimmigrant visa application fee is $200 for visitor visas\napply online"
    stats = diff_stats(old, new)
    assert stats["added_lines"] == 1 and stats["removed_lines"] == 1
    assert any("200" in s for s in stats["samples"])


def test_updates_json_schema(tmp_path):
    entry = {"date": "2026-12-01", "source_id": "x", "title": "t",
             "organisation": "o", "country": "c", "url": "u",
             **diff_stats("a b", "a c")}
    json.dumps({"checked_at": "2026-12-01T00:00:00+00:00", "updates": [entry]})
